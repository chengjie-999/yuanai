"""
JWT 鉴权中间件。
公开路径：/、/health、/api/v1/auth/*、/api/v1/knowledge/img、/api/v1/analysis/rfm-chart
其他所有路径需要 Authorization: Bearer <token> 或 ?token=<token>
"""
import asyncio
import json
import logging
from datetime import datetime
from fastapi import Request
from api.v1.auth.utils import verify_token, verify_sse_token
from api.v1.exceptions import Unauthorized, Forbidden

logger = logging.getLogger(__name__)

# C3（2026-10-29）：chat/image 与 knowledge/img 移出公开白名单——
# 改走 ?token= 鉴权（见 _extract_token 分支）
PUBLIC_PATHS = ["/", "/health", "/docs", "/openapi.json", "/api/v1/auth/login", "/api/v1/auth/check", "/api/v1/auth/register", "/api/v1/agent/register", "/api/v1/stats/visit", "/api/v1/docs/readme", "/api/v1/docs/guide", "/api/v1/docs/list", "/api/v1/docs/asset",
                 "/api/v1/docs/agreement",  # C11：协议公开端点（登录前可读）
                 "/api/v1/auth/appeal",  # C7：冻结申诉公开端点（被冻结用户无法登录）
                 "/api/v1/auth/email-code",   # R1'：邮箱验证码发送（登录前）
                 "/api/v1/auth/email-login",  # R1'：邮箱验证码登录（注册登录合一）
                 "/api/v1/auth/user-avatar",  # 用户头像公开端点（uid 白名单，非敏感）
                 "/api/v1/share",  # V1-4 会话分享公开页（用户主动分享产物，含 AI 标识与举报入口）
                 "/api/v1/payment-qr",  # 收款码（公开展示给用户扫码，非敏感）
                 "/api/v1/agents",  # T22 智能体面（2026-11-20）：公开白名单文档端点自鉴权（todo.md 凭据校验在端点内）
                 "/api/v1/agent/pair/init",  # T61-C3 设备码配对：本地首启（无凭据，码即凭证）
                 "/api/v1/agent/pair/poll"]  # T61-C3 设备码配对：本地轮询（码即凭证）


def is_public(path: str) -> bool:
    for p in PUBLIC_PATHS:
        if path == p or path.startswith(p + "/") or path.startswith(p + "?"):
            return True
    return False


def _extract_token(request: Request) -> str:
    """从 Authorization header（优先）或 query 参数提取 token。
    query token 仅对无法携带 header 的场景开放：WebSocket 升级、iframe 加载的图表资源。"""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    path = request.url.path
    # WebSocket 升级请求无法携带 Authorization header，只能通过 query 参数
    # iframe src 同理（MessageBubble/AnalysisResultView/大屏的 plotly 图表）
    # 知识星球笔记图片/导图原文件同理（<img>/<iframe> 带不上 header，走 ?token=）
    # Agent exe 下载同理（2026-11-06）：<a href> 浏览器导航下载才有原生进度条，
    # 带不上 header——token 走 query（与 chat/image 同款先例；文件本身 nginx
    # 静态可公开，码归属校验在端点内，风险可控）
    if path.startswith("/api/v1/agent/ws") or path.startswith("/api/v1/data/script-html") \
            or path.startswith("/api/v1/data/analysis-html") \
            or path.startswith("/api/v1/data/dashboard-html") \
            or path.startswith("/api/v1/planet/asset") \
            or path.startswith("/api/v1/analysis/rfm-chart") \
            or path.startswith("/api/v1/admin/file-html") \
            or path.startswith("/api/v1/admin/file-media") \
            or path.startswith("/api/v1/chat/image") \
            or path.startswith("/api/v1/knowledge/img") \
            or path.startswith("/api/v1/agent/download-exe") \
            or (path.startswith("/api/v1/planet/maps") and path.endswith("/origin")):
        return request.query_params.get("token", "")
    return ""


async def auth_middleware(request: Request, call_next):
    path = request.url.path

    # Agent WebSocket 连接与 vault 同步 REST 由端点自行鉴权
    #（JWT 或 agent_secret / X-Agent-Id+Secret），中间件直接放行
    if (path.startswith("/api/v1/agent/ws") or path.startswith("/api/v1/agent/planet")
            or path.startswith("/api/v1/agent/plan")
            or path.startswith("/api/v1/agent/bridge-memory")
            or path.startswith("/api/v1/agent/knowledge")
            or path.startswith("/api/v1/agent/usage")
            or path.startswith("/api/v1/agent/memory")
            or path.startswith("/api/v1/agent/llm")  # T5 LLM 云端代理（设备凭据自鉴权）
            or path.startswith("/api/v1/agent/my-profile")  # 本机账号归属（设备凭据自鉴权，2026-11-08）
            or path.startswith("/api/v1/agent/my-theme")  # T2 终端主题（设备凭据自鉴权，2026-11-18）
            or path.startswith("/api/v1/agent/billing")  # 0037 脚本计费检查（设备凭据自鉴权，2026-11-19）
            or path.startswith("/api/v1/agent/chat-token")  # 终端第三端：设备凭据换会话 JWT（#40，2026-11-12）
            or path.startswith("/api/v1/agent/jobs")  # T61 作业队列（设备凭据自鉴权，2026-12-10）
            or path.startswith("/api/v1/agent/activity")):  # O1 活动上报（设备凭据自鉴权）
        return await call_next(request)

    if is_public(path):
        return await call_next(request)

    # 注意：ASGI 中间件里 raise AppError 不会被 FastAPI 异常处理器接管
    #（ServerErrorMiddleware 对非 HTTPException 一律 500），必须直接返回 JSONResponse
    from fastapi.responses import JSONResponse

    def _err(status_code: int, detail: str) -> JSONResponse:
        # T66-4（2026-12-11）：中间件直返错误也带 request_id（与统一异常体
        # 同口径；request_id_middleware 最外层先行，state 已设置）
        return JSONResponse(status_code=status_code, content={
            "detail": detail, "request_id": getattr(request.state, "request_id", "")})

    token = _extract_token(request)
    if not token:
        return _err(401, "未提供 token")

    payload = verify_token(token)
    if payload:
        request.state.user_id = payload["user_id"]
        request.state.role = payload["role"]
        request.state.username = payload.get("username", "")
    else:
        sse = verify_sse_token(token)
        if sse:
            request.state.user_id = sse[0]
            request.state.role = sse[1]
            request.state.username = ""
        else:
            return _err(401, "token 无效或已过期")

    # 冻结检查（S1.2 修复：sse token 分支 payload 为 None，原来在此抛 TypeError 被
    # except 吞掉 → 冻结检查失效；统一改读 request.state.user_id）
    # S3.4：JWT 吊销——payload.tv 快照落后于用户 token_version 即 401
    #（老 token 无 tv 视作 0；sse 短期令牌跳过该检查）
    # T23-P2（2026-11-22）：已冻结态 Redis 缓存 60s——此前每请求同步查库
    #（冻结用户高频请求打 DB）；只缓存已冻结（冻结即时生效、解冻延迟 ≤60s）
    from db.session import get_db, User
    try:
        uid = request.state.user_id
        if _check_frozen_cached(uid):
            return _err(403, "账号已被冻结")

        # T66-1（2026-12-11）：用户认证态（tv/frozen/exists）缓存 60s——命中则
        # 冻结/tv/存在性检查零 DB 查询；未命中查库走 asyncio.to_thread（同步
        # 查库放工作线程，防阻塞事件循环——单 worker 高并发吞吐关键）；
        # 改密/吊销/冻结解冻端点主动失效缓存（invalidate_auth_state）
        state = _get_auth_state_cached(uid)
        if state is None:
            def _query_user():
                db = get_db()
                with db.session() as sess:
                    return sess.query(User).filter_by(id=uid).first()

            user = await asyncio.to_thread(_query_user)
            state = {
                "tv": user.token_version or 0 if user else 0,
                "frozen": user.frozen_until.isoformat() if user and user.frozen_until else None,
                "exists": user is not None,
            }
            _cache_auth_state(uid, state)

        frozen = state.get("frozen")
        if frozen and datetime.fromisoformat(frozen) > datetime.utcnow():
            _cache_frozen(uid, datetime.fromisoformat(frozen))
            return _err(403, "账号已被冻结")
        tv = state.get("tv") or 0
        if payload and tv and int(payload.get("tv") or 0) < tv:
            return _err(401, "token 已失效，请重新登录")
        # 2026-10-19 修复：admin 删除用户后仍放行——JWT 过期前可以已删用户
        # 身份继续工作；补 401 收口（exists=False 已进缓存，60s 内免查库）
        if payload and state.get("exists") is False:
            return _err(401, "账号不存在，请重新登录")
        # 并发登录数限制（2026-10-30）：仅登录签发的 token（sess 标记）校验——
        # 超过 5 台时最旧会话被踢，此处 401；桥接/长令牌不带标记不受影响；
        # Redis 故障 fail-open（不限流）
        if payload and payload.get("sess") == 1:
            from api.v1.auth.utils import is_login_session_valid
            valid = await asyncio.to_thread(is_login_session_valid, uid, payload.get("jti") or "")
            if not valid:
                return _err(401, "账号已在其他设备登录（最多 5 台），当前会话已下线，请重新登录")
    except Exception:
        logger.exception("冻结检查时数据库异常")

    response = await call_next(request)
    # T63-C1（2026-12-11）：admin 的每个响应统一刷新 xy_fe cookie（Max-Age 重置
    # 为 1 天）——登录时只设一次、到期被浏览器删除后管理员会分流回 stable 老版；
    # 管理员每天用页面/API 即自动续期，token 有效期内永远看 next。cookie 仅 UI
    # 分流无安全含义，任何响应（含 4xx/流式）刷新均无风险。
    if getattr(request.state, "role", "") == "admin":
        from api.v1.auth.utils import set_fe_cookie
        set_fe_cookie(response)
    return response


def _check_frozen_cached(uid: int) -> bool:
    """冻结态缓存读（T23-P2）：命中且未过期 → True（免查库）；过期惰性清。
    Redis 故障 → False 回落查库路径。"""
    try:
        from db.redis_client import get_redis
        rds = get_redis()
        v = rds.get(f"freeze:{uid}")
        if v is not None:
            if str(v) > datetime.utcnow().isoformat():
                return True
            try:
                rds.delete(f"freeze:{uid}")
            except Exception:
                pass
    except Exception:
        pass
    return False


def _cache_frozen(uid: int, frozen_until) -> None:
    """冻结态缓存写（T23-P2）：TTL 60s；失败静默（缓存是优化面）"""
    try:
        from db.redis_client import get_redis
        get_redis().set(f"freeze:{uid}", frozen_until.isoformat(), ex=60)
    except Exception:
        pass


def _get_auth_state_cached(uid: int):
    """T66-1（2026-12-11）：用户认证态缓存读——命中返回 dict（tv/frozen/exists），
    未命中/Redis 故障返回 None（回落查库路径）"""
    try:
        from db.redis_client import get_redis
        v = get_redis().get(f"authstate:{uid}")
        if v is not None:
            return json.loads(v)
    except Exception:
        pass
    return None


def _cache_auth_state(uid: int, state: dict) -> None:
    """T66-1：用户认证态缓存写（TTL 60s）；失败静默（缓存是优化面）"""
    try:
        from db.redis_client import get_redis
        get_redis().set(f"authstate:{uid}", json.dumps(state), ex=60)
    except Exception:
        pass


def invalidate_auth_state(uid: int) -> None:
    """T66-1：主动失效用户认证态缓存——改密/吊销/冻结解冻端点调用，
    token_version/frozen 变更即时生效（不等 60s TTL）；同时清 freeze 缓存
    使解冻立即生效（原口径解冻延迟 ≤60s）。失败静默（最坏回落查库/60s 延迟）。"""
    try:
        from db.redis_client import get_redis
        rds = get_redis()
        rds.delete(f"authstate:{uid}")
        rds.delete(f"freeze:{uid}")
    except Exception:
        pass


async def rate_limit_middleware(request: Request, call_next):
    """API 全局限流中间件（在认证中间件之前执行）"""
    from api.v1.ratelimit import api_limiter, auth_limiter, upload_limiter, get_client_ip

    path = request.url.path

    # 跳过公开路径和非 API 路径
    if path in ("/", "/health", "/docs", "/openapi.json"):
        return await call_next(request)

    # 代码监控免限流（前端轮询频繁）
    if path.startswith("/api/v1/monitor"):
        return await call_next(request)

    # 后台管理免通用限流（JWT+admin 双重保护；仪表盘/分析页 15s 轮询频繁，
    # 60 次/分会把正常使用打爆 429）
    if path.startswith("/api/v1/admin/"):
        return await call_next(request)

    ip = get_client_ip(request)

    # 中间件里 raise AppError 不会被 FastAPI 异常处理器接管，必须直接返回 429 响应
    from fastapi.responses import JSONResponse
    from api.v1.exceptions import AppError
    try:
        # 注册/安装码使用严格限流（S3.5：防枚举爆破）。
        # 2026-10-19 修复：login 移出中间件——auth/login 端点自身已 check 一次，
        # 此前双计导致 5 次/分钟实际约 3 次即 429
        if path.startswith("/api/v1/auth/register") \
                or path.startswith("/api/v1/agent/register") \
                or path.startswith("/api/v1/agent/pair/init"):  # T61-C3 防刷行（建行严格限流）
            # T66-1（2026-12-11）：同步 Redis INCR 放工作线程，防阻塞事件循环；
            # AppError 经 await 传播至下方 except 捕获
            await asyncio.to_thread(auth_limiter.check, ip)
        # 上传端点使用中等限流
        elif path.startswith("/api/v1/data/upload"):
            await asyncio.to_thread(upload_limiter.check, ip)
        # 其他 API 使用通用限流
        elif path.startswith("/api/"):
            await asyncio.to_thread(api_limiter.check, ip)
    except AppError as e:
        # T66-4（2026-12-11）：限流 429 同统一口径（request_id 头由外层保证）
        return JSONResponse(status_code=e.status_code, content={
            "detail": e.user_msg, "request_id": getattr(request.state, "request_id", "")})

    return await call_next(request)


async def request_id_middleware(request: Request, call_next):
    """T66-4（2026-12-11）：每请求生成 request_id——异常统一体回传同值 +
    X-Request-Id 响应头（客户端报错可回传排查；CORS 已 expose）。
    注册在最外层（最后 add，最先执行）。"""
    import uuid
    request.state.request_id = uuid.uuid4().hex[:12]
    response = await call_next(request)
    response.headers["X-Request-Id"] = request.state.request_id
    return response


def get_user_id(request: Request) -> int:
    """从 request.state 获取当前用户 ID，未认证返回 0"""
    return getattr(request.state, "user_id", 0)


def require_user(request: Request) -> int:
    """登录用户 ID 统一入口（T23-P2 2026-11-22）：`getattr(user_id)+401 样板`
    散落 35+ 处、_uid 三份重复——收口到此一处；未登录 401。"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise Unauthorized("未登录")
    return uid


def require_admin(request: Request):
    role = getattr(request.state, "role", "")
    if role != "admin":
        raise Forbidden("仅管理员可执行此操作")
