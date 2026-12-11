import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ORJSONFastResponse(JSONResponse):
    """T66-3（2026-12-11）：orjson 快速响应类（自研 15 行同款）。

    背景：FastAPI 0.136 官方 ORJSONResponse 已标 deprecated（框架对带
    response_model 的端点内置 Pydantic 直序列化，更快）；但本项目大量端点
    裸返回 dict/list（无 response_model）仍走 default_response_class——
    标准 json.dumps 纯 Python 慢数倍，orjson（Rust）仍是有效收益。
    自研绕开 deprecation 警告：orjson 原生 datetime/date/uuid；Decimal 转
    float（与标准 jsonable_encoder 链路同口径）；未知类型 default=str
    兜底（宁可降级成字符串也不 500）。
    """
    media_type = "application/json"

    def render(self, content) -> bytes:
        import orjson
        from decimal import Decimal

        def _default(obj):
            if isinstance(obj, Decimal):
                return float(obj)
            return str(obj)

        return orjson.dumps(content, default=_default)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

from api.v1 import init_router
from api.v1.chat.router import router as chat_router
from api.v1.tools.router import router as tools_router
from api.v1.auth.router import router as auth_router
from api.v1.stats.router import router as stats_router
from api.v1.docs_router import router as docs_router
from api.v1.admin.router import router as admin_router
from api.v1.data.router import router as data_router
from api.v1.knowledge.router import router as knowledge_router
from api.v1.agent.router import router as agent_router
from api.v1.agent.llm_proxy import router as llm_proxy_router
from api.v1.agent_docs import router as agent_docs_router  # T22 智能体面（2026-11-20）
from api.v1.chat.share import router as share_router
from api.v1.payments import router as payments_router
from api.v1.subscriptions import router as subscriptions_router  # 0039 订阅档（2026-11-21）
from api.v1.analysis.rfm import router as rfm_router
from api.v1.monitor.router import router as monitor_router
from api.v1.elements import router as elements_router  # T43 元素周期表（2026-12-06）
from api.v1.simulation import router as simulation_router  # T44 生态模型模拟（2026-12-06）
from api.v1.medical.router import router as medical_router
from api.v1.voice.router import router as voice_router
from api.v1.planet.router import router as planet_router
from api.v1.planet.candidates import router as candidates_router  # T6-P1 候选区（2026-11-21）
from api.v1.agent.planet_sync import router as planet_sync_router
from api.v1.plan.router import router as plan_router
from api.v1.agent.plan_sync import router as plan_sync_router
from api.v1.agent.workspace import router as agent_workspace_router  # T26 工作台（2026-11-23）
from api.v1.agent.projects import router as agent_projects_router  # T56 项目工作台（2026-12-09）
from api.v1.agent import jobs as agent_jobs  # T61 云边连接 v2（2026-12-10）
from api.v1.agent import pairing as agent_pairing  # T61-C3 设备码配对（2026-12-10）
from api.v1.middleware import auth_middleware, rate_limit_middleware, request_id_middleware
from api.v1.exceptions import (AppError, app_error_handler, http_exception_handler,
                               validation_error_handler, unhandled_exception_handler)
from api.v1.announcements import router as announcements_router, auto_deploy_announcement
from utils.data_path import root_path

# S3.5：生产关 /docs 与 /openapi.json（收敛接口面）；开发保持可用
_PROD = os.getenv("APP_ENV", "") == "production"


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # T61（2026-12-10）：作业清扫器随进程启动（执行中超时/排队超时重排/终态清理）
    sweeper = asyncio.create_task(agent_jobs.job_sweeper())
    yield
    # T62 阶段 0（2026-12-10）：优雅停机——清扫器收尾 + WS close 1001
    #（客户端感知「服务器重启」走 jitter 退避，不误判为鉴权失败）
    sweeper.cancel()
    from api.v1.agent.router import close_all_ws
    try:
        await close_all_ws()
    except Exception:
        pass


# T66-3（2026-12-11）：默认响应类换 orjson（比标准 json 快数倍；requirements
# 已有 orjson==3.11.7）。仅影响「直接 return dict/list 的端点」；SSE 流式/
# FileResponse/各处显式 JSONResponse 不受影响。
app = FastAPI(title="小元AI API", version="1.0.0",
              lifespan=_lifespan,
              default_response_class=ORJSONFastResponse,
              docs_url=None if _PROD else "/docs",
              redoc_url=None if _PROD else "/redoc",
              openapi_url=None if _PROD else "/openapi.json")
# T66-4（2026-12-11）：统一异常体 {code, detail, request_id}——四种来源全覆盖
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

_CORS_ORIGINS = os.getenv("CORS_ORIGINS", "").split(",") if os.getenv("CORS_ORIGINS") else [
    "https://cjyuanai.cn",
    "https://www.cjyuanai.cn",
    "http://localhost:8080",
    "http://localhost:5173",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-Id"],  # T66-4：前端可读 request_id 上报排查
)

# 部署自动公告（2026-10-31）：检测 git HEAD 变化，首次部署/每次更新各发一条
try:
    auto_deploy_announcement()
except Exception:
    pass

qimg_dir = os.path.join(root_path(), 'data', 'qimg')
os.makedirs(qimg_dir, exist_ok=True)
chat_img_dir = os.path.join(root_path(), 'data', 'chat_images')
os.makedirs(chat_img_dir, exist_ok=True)
planet_dir = os.path.join(root_path(), 'data', 'planet')
os.makedirs(planet_dir, exist_ok=True)

spider_router = init_router()
app.include_router(spider_router, prefix="/api/v1/spider", tags=["spider"])
app.include_router(announcements_router)
app.include_router(chat_router, prefix="/api/v1", tags=["chat"])
app.include_router(tools_router, prefix="/api/v1", tags=["tools"])
app.include_router(auth_router, prefix="/api/v1", tags=["auth"])
app.include_router(stats_router, prefix="/api/v1", tags=["stats"])
app.include_router(docs_router)
app.include_router(admin_router, prefix="/api/v1", tags=["admin"])
app.include_router(data_router, prefix="/api/v1", tags=["data"])
app.include_router(knowledge_router, prefix="", tags=["knowledge"])
app.include_router(agent_router, prefix="/api/v1", tags=["agent"])
app.include_router(agent_jobs.router, prefix="/api/v1", tags=["agent"])  # T61 作业队列（2026-12-10）
app.include_router(agent_pairing.router, prefix="/api/v1", tags=["agent"])  # T61-C3 设备码配对
app.include_router(rfm_router, prefix="/api/v1", tags=["analysis"])
app.include_router(monitor_router, prefix="/api/v1", tags=["monitor"])
app.include_router(elements_router, prefix="/api/v1", tags=["elements"])
app.include_router(simulation_router, prefix="/api/v1", tags=["simulation"])
app.include_router(medical_router, prefix="/api/v1", tags=["medical"])
app.include_router(voice_router, prefix="/api/v1", tags=["voice"])
app.include_router(planet_router, prefix="", tags=["planet"])
app.include_router(candidates_router, tags=["planet-candidates"])  # T6-P1 候选区（2026-11-21）
app.include_router(planet_sync_router, tags=["agent-planet"])
app.include_router(plan_router, prefix="", tags=["plan"])
app.include_router(plan_sync_router, tags=["agent-plan"])
app.include_router(agent_workspace_router, tags=["agent-workspace"])
app.include_router(agent_projects_router, tags=["agent-projects"])  # T56 项目工作台（2026-12-09）
app.include_router(llm_proxy_router, tags=["agent-llm"])  # T5：用户 Agent LLM 云端代理
app.include_router(share_router, tags=["share"])  # V1-4 会话分享（公开 GET /share）
app.include_router(payments_router, tags=["payments"])  # 盈利 MVP 充值链路
app.include_router(subscriptions_router, tags=["subscriptions"])  # 0039 订阅档（2026-11-21）
app.include_router(agent_docs_router)  # T22：网站智能体面 /agents/{name}.md（2026-11-20）

app.middleware("http")(rate_limit_middleware)  # 先限流
app.middleware("http")(auth_middleware)        # 再鉴权
app.middleware("http")(request_id_middleware)  # T66-4：最外层（最先执行，全部路径覆盖）

# T43-C3（2026-12-06）：内置数据集幂等 seed（元素周期表 CSV → datasets 表）。
# 失败仅告警不阻断启动——seed 是分析管线的增值数据，缺了不影响主链路。
try:
    from db.session import get_db
    get_db().ensure_builtin_dataset()
except Exception:
    import logging
    logging.getLogger("api.main").warning("builtin dataset seed failed", exc_info=True)

# 注（2026-11-28 修复）：T28 灰度发布的 stable 初始化原在此处——后端容器
# 看不到前端容器的 /usr/share/nginx/html（无共享卷），初始化静默落空导致
# 白屏。文件操作已收口到前端容器入口脚本 deploy/frontend-entrypoint.sh
# （共享卷 html_data + .ops 命令通道，见 api/v1/admin/release.py）。


@app.get("/")
def root():
    return {"message": "小元AI API 运行中"}


_health_cache = None  # T62 阶段 0：/health 计数 60s 缓存（监控高频拉取不打重查询）


@app.get("/health")
def health_check():
    """T62 阶段 0（2026-12-10）扩展：DB 连通 + 消息表行数 + 作业积压，
    状态 healthy/degraded——火山云监控拉本端点告警（免费额度），超阈值
    （config.settings CHAT_TABLE_WARN_ROWS / JOBS_BACKLOG_WARN）或 DB 不通
    即 degraded。计数带 60s 缓存，监控高频拉取不打重查询。"""
    import time
    global _health_cache
    if _health_cache and time.time() - _health_cache["ts"] < 60:
        return _health_cache["body"]
    checks, status = {}, "healthy"
    try:
        from db.session import get_db as _get_db
        from sqlalchemy import text
        with _get_db().session() as sess:
            sess.execute(text("SELECT 1"))
            checks["db"] = "ok"
            for key, sql in (
                    ("ai_chat_rows", "SELECT COUNT(*) FROM ai_chat"),
                    ("ai_chat_archive_rows", "SELECT COUNT(*) FROM ai_chat_archive"),
                    ("jobs_backlog",
                     "SELECT COUNT(*) FROM agent_jobs WHERE status IN ('queued','claimed')"),
            ):
                try:
                    checks[key] = sess.execute(text(sql)).scalar()
                except Exception:
                    checks[key] = None  # 表未建（旧库/迁移前）→ 跳过该检查
    except Exception:
        checks["db"] = "error"
        status = "degraded"
    else:
        from config.settings import CHAT_TABLE_WARN_ROWS, JOBS_BACKLOG_WARN
        if (checks.get("ai_chat_rows") or 0) >= CHAT_TABLE_WARN_ROWS \
                or (checks.get("jobs_backlog") or 0) >= JOBS_BACKLOG_WARN:
            status = "degraded"
    _health_cache = {"ts": time.time(), "body": {"status": status, "checks": checks}}
    return _health_cache["body"]


if __name__ == "__main__":
    import uvicorn

    # S3.5：开发默认绑 127.0.0.1 + 无 reload（局域网不暴露；需对外可设 HOST/RELOAD env）
    host = os.getenv("HOST", "127.0.0.1")
    reload_flag = os.getenv("RELOAD", "0") == "1"
    uvicorn.run("api.main:app", host=host, port=8000, reload=reload_flag)
