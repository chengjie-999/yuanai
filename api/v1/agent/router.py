"""Agent WebSocket Hub：管理本地 Agent 连接，中继消息"""

import asyncio
import json
import logging
import os
import secrets
from datetime import datetime
from typing import Dict

import time
from pydantic import BaseModel
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Request, HTTPException

# T61（2026-12-10）：作业队列双协议——pending 队列迁入 jobs 模块（WS/作业共用），
# 本模块保留 re-export 兼容旧引用（chat/router.py 等）
from api.v1.agent import jobs

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent", tags=["agent"])

# agent_id → WebSocket
_agents: Dict[str, WebSocket] = {}

# agent_id → agent info
_agent_info: Dict[str, dict] = {}

# REST 上报的活动（O1 观测 2026-10-26）：无 WS 连接的轻量客户端（yuancc hooks）
# 经 /agent/activity 上报的元数据活动——agent_id → [{message, detail, time}]（最近 20 条）
_rest_activities: Dict[str, list] = {}

# T61：pending 队列单一事实源在 api.v1.agent.jobs（双协议共用），此处 re-export
get_pending_queue = jobs.get_pending_queue
cleanup_pending = jobs.cleanup_pending

HEARTBEAT_INTERVAL = 30

# T36（2026-12-04）斜杠命令清单缓存：agent_id → (epoch, commands)——web/手机
# 输入框 / 浮层数据源；本机命令只有本机知道，经 WS list_commands 查询，
# 60s 缓存避免每次键入都问本机
_commands_cache: Dict[str, tuple] = {}

# T37 C1（2026-12-04）工作目录缓存：agent_id → (epoch, snapshot)——CC 窗口
# cwd 条数据源（经 WS get_cwd 查询；set_cwd 成功后失效重建）
_cwd_cache: Dict[str, tuple] = {}

async def query_agent_commands(agent_id: str, timeout: float = 5.0) -> list:
    """问本机 Agent 要斜杠命令清单（离线/超时返回 []，前端兜底显示内置命令）。
    T61 双协议：作业队列在线优先，WS 兜底。"""
    cached = _commands_cache.get(agent_id)
    if cached and time.time() - cached[0] < 60:
        return cached[1]
    if jobs.is_job_online(agent_id):
        res = await jobs.agent_rpc(agent_id, "list_commands", {}, timeout,
                                   {"commands": []})
        commands = (res.get("commands") or []) if isinstance(res, dict) else []
        _commands_cache[agent_id] = (time.time(), commands)
        return commands
    ws = _get_connected(agent_id)
    if not ws:
        return []
    rid = f"cmd-{secrets.token_hex(8)}"
    q = get_pending_queue(rid)
    _pending_owner[rid] = agent_id
    try:
        await ws.send_json({"type": "list_commands", "request_id": rid})
        try:
            event = await asyncio.wait_for(q.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return []
        commands = (event.get("data") or {}).get("commands") or []
        _commands_cache[agent_id] = (time.time(), commands)
        return commands
    finally:
        cleanup_pending(rid)


_CWD_OFFLINE = {"ok": False, "cwd": "", "is_git": False, "branch": "", "detail": "本机 Agent 离线"}


async def _cwd_ws_call(agent_id: str, msg: dict, timeout: float = 5.0) -> dict:
    """工作目录查询/切换公共通道（get_cwd / set_cwd 共用；T61 双协议：
    作业队列在线优先，WS 兜底）；离线/超时/异常一律返回 ok=False + 人话 detail，
    前端降级「未知目录」"""
    if jobs.is_job_online(agent_id):
        payload = dict(msg)
        kind = payload.pop("type", "get_cwd")
        return await jobs.agent_rpc(agent_id, kind, payload, timeout,
                                    dict(_CWD_OFFLINE))
    ws = _get_connected(agent_id)
    if not ws:
        return dict(_CWD_OFFLINE)
    rid = f"cwd-{secrets.token_hex(8)}"
    q = get_pending_queue(rid)
    _pending_owner[rid] = agent_id
    try:
        await ws.send_json(dict(msg, request_id=rid))
        try:
            event = await asyncio.wait_for(q.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return {"ok": False, "cwd": "", "is_git": False, "branch": "",
                    "detail": "本机 Agent 响应超时"}
        data = (event.get("data") or {}) if isinstance(event, dict) else {}
        if not isinstance(data, dict) or not data.get("cwd"):
            return {"ok": bool(data.get("ok")), "cwd": "", "is_git": False,
                    "branch": "", "detail": data.get("detail") or "本机返回异常"}
        return data
    finally:
        cleanup_pending(rid)


async def query_agent_cwd(agent_id: str, timeout: float = 5.0) -> dict:
    """问本机 Agent 当前工作目录（60s 缓存；离线返回 ok=False 供前端降级）"""
    cached = _cwd_cache.get(agent_id)
    if cached and time.time() - cached[0] < 60:
        return cached[1]
    snap = await _cwd_ws_call(agent_id, {"type": "get_cwd"}, timeout)
    _cwd_cache[agent_id] = (time.time(), snap)
    return snap


async def set_agent_cwd(agent_id: str, path: str, timeout: float = 8.0) -> dict:
    """让本机 Agent 切换工作目录（本机侧 validate_target 校验 + 写 cc_config；
    成功后清缓存——下一条消息起生效）"""
    snap = await _cwd_ws_call(agent_id, {"type": "set_cwd", "path": str(path or "")},
                              timeout)
    if snap.get("ok"):
        _cwd_cache[agent_id] = (time.time(), snap)
    return snap


async def _screenshot_ws_call(agent_id: str, monitor: int, timeout: float = 6.0) -> dict:
    """T41（2026-12-05）：截屏请求（T61 双协议：作业队列在线优先，WS 兜底；
    截屏执行含 mss 抓取+JPEG 压缩给 6s）。离线/超时/异常一律 ok=False + 人话 detail。
    单次即焚——作业结果仅经内存回传，响应不落库不缓存（截屏=屏幕全部内容敏感数据）。"""
    if jobs.is_job_online(agent_id):
        return await jobs.agent_rpc(agent_id, "take_screenshot",
                                    {"monitor": int(monitor)}, timeout,
                                    {"ok": False, "detail": "本机 Agent 离线"})
    ws = _get_connected(agent_id)
    if not ws:
        return {"ok": False, "detail": "本机 Agent 离线"}
    rid = f"shot-{secrets.token_hex(8)}"
    q = get_pending_queue(rid)
    jobs.set_pending_owner(rid, agent_id)
    try:
        await ws.send_json({"type": "take_screenshot", "request_id": rid,
                            "monitor": int(monitor)})
        try:
            event = await asyncio.wait_for(q.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return {"ok": False, "detail": "本机 Agent 响应超时"}
        data = (event.get("data") or {}) if isinstance(event, dict) else {}
        if not isinstance(data, dict) or not data.get("image"):
            return {"ok": False, "detail": data.get("detail") or "本机返回异常"}
        return data
    finally:
        cleanup_pending(rid)


def _get_agent_status(request: Request, include_activities: bool = False) -> list[dict]:
    """返回 Agent 状态列表（admin 看全部，普通用户只看自己的）"""
    from api.v1.auth.utils import verify_token
    from api.v1.middleware import _extract_token

    token = _extract_token(request)
    payload = verify_token(token) if token else None
    current_user = str(payload.get("user_id", 0)) if payload else "0"
    is_admin = payload.get("role") == "admin" if payload else False

    # 普通用户可见范围：旧模式直连（agent_id==user_id）+ 一对一绑定的设备
    allowed_ids = {current_user}
    if payload and not is_admin:
        bound = _get_bound_agent_id(int(payload["user_id"]))
        if bound:
            allowed_ids.add(bound)

    result = []
    for agent_id in list(_agents.keys()):
        if not is_admin and agent_id not in allowed_ids:
            continue
        info = _agent_info.get(agent_id, {})
        entry = {
            "agent_id": agent_id,
            "agent_name": info.get("agent_name", agent_id),
            "capabilities": info.get("capabilities", []),
            "online": True,
            "last_heartbeat": info.get("last_heartbeat", ""),
            # vault 同步状态（前端知识星球页徽标；无该键 = 未启用）
            "vault_sync": info.get("vault_sync", {}),
            "vault_sync_time": info.get("vault_sync_time", ""),
        }
        if include_activities:
            entry["activities"] = _merged_activities(agent_id)
        result.append(entry)

    # Claude Code 桥接进程对白名单用户可见（前端据此给「⌘ Claude Code」按钮置灰/点亮）
    from config.settings import CLAUDE_BRIDGE_AGENT_ID, CLAUDE_BRIDGE_ALLOWED_USERNAMES
    bridge_id = str(CLAUDE_BRIDGE_AGENT_ID)
    # 跳过主循环已包含的情况（桥接用户本人 / admin 看全部），避免重复条目
    if CLAUDE_BRIDGE_AGENT_ID and bridge_id in _agents and not any(e["agent_id"] == bridge_id for e in result):
        username = payload.get("username", "") if payload else ""
        if is_admin or (username and username in CLAUDE_BRIDGE_ALLOWED_USERNAMES):
            info = _agent_info.get(bridge_id, {})
            entry = {
                "agent_id": bridge_id,
                "agent_name": info.get("agent_name", "Claude Code 桥接"),
                "capabilities": info.get("capabilities", ["claude_code"]),
                "online": True,
                "last_heartbeat": info.get("last_heartbeat", ""),
            }
            if include_activities:
                entry["activities"] = _merged_activities(bridge_id)
            result.append(entry)

    # T61（2026-12-10）：作业协议在线设备（新客户端无 WS）也进清单——插在
    # 绑定离线段之前，避免同设备被离线段重复追加
    for device_id, hello in list(jobs._job_hello.items()):
        if not jobs.is_job_online(device_id):
            continue
        if any(e["agent_id"] == device_id for e in result):
            continue
        if not is_admin and device_id not in allowed_ids:
            continue
        result.append({
            "agent_id": device_id,
            "agent_name": hello.get("agent_name") or f"设备{device_id}",
            "capabilities": hello.get("capabilities") or [],
            "online": True,
            "last_heartbeat": "",
        })

    # T57（2026-12-09 用户拍板「检测用户有没有本地，不要用户有了还给他安装包」）：
    # 已绑定但离线的设备也进用户侧清单（online=False）——前端据此区分
    # 「有本地未启动」与「没有本地」，悬浮提示不再给已装用户推安装包。
    if payload and not is_admin:
        bound = _get_bound_agent_id(int(payload["user_id"]))
        if bound and not any(e["agent_id"] == bound for e in result):
            name = f"设备{bound}"
            try:
                from db.session import get_db, AgentDevice
                db = get_db()
                with db.session() as sess:
                    dev = sess.query(AgentDevice).filter_by(id=int(bound)).first()
                    if dev:
                        name = dev.machine_name or name
            except Exception:
                pass
            result.append({
                "agent_id": bound,
                "agent_name": name,
                "capabilities": [],
                "online": False,
                "last_heartbeat": "",
            })

    # O3（2026-10-26）：REST 上报的离线设备活动（yuancc hooks 无 WS 连接）——
    # 设备离线也把「在干活」展示出来（标注离线上报）
    if include_activities:
        for agent_id in list(_rest_activities.keys()):
            if agent_id in _agents:
                continue  # 在线设备已在主循环合并
            if not is_admin and agent_id not in allowed_ids:
                continue
            rest = _rest_activities.get(agent_id, [])
            if not rest:
                continue
            name = agent_id
            if agent_id.isdigit():
                try:
                    from db.session import get_db, AgentDevice
                    db = get_db()
                    with db.session() as sess:
                        dev = sess.query(AgentDevice).filter_by(id=int(agent_id)).first()
                        if dev:
                            name = dev.machine_name or agent_id
                except Exception:
                    pass
            result.append({
                "agent_id": agent_id,
                "agent_name": f"{name}（离线上报）",
                "capabilities": [],
                "online": False,
                "last_heartbeat": "",
                "activities": list(reversed(rest[-10:])),
            })
    return result


def _merged_activities(agent_id: str) -> list:
    """WS 活动与 REST 上报活动合并（O3 2026-10-26）：按时间排序取最近 10 条倒序"""
    acts = list(_agent_info.get(agent_id, {}).get("activities", []))
    acts += list(_rest_activities.get(agent_id, []))
    acts.sort(key=lambda a: a.get("time", ""))
    return list(reversed(acts[-10:]))


@router.get("/status")
async def agent_status(request: Request):
    return _get_agent_status(request)


@router.get("/commands")
async def agent_commands(request: Request):
    """T36（2026-12-04）：本机斜杠命令清单（web/手机输入框 / 浮层）——
    查询当前用户绑定的本地 Agent；离线/超时返回 []，前端兜底内置命令"""
    from api.v1.auth.utils import verify_token
    from api.v1.middleware import _extract_token

    token = _extract_token(request)
    payload = verify_token(token) if token else None
    if not payload:
        raise HTTPException(status_code=401, detail="未登录")
    agent_id = _get_bound_agent_id(int(payload["user_id"]))
    if not agent_id:
        return {"commands": []}
    commands = await query_agent_commands(str(agent_id))
    return {"commands": commands}


def _require_bound_agent(request: Request) -> str:
    """T37 C1（2026-12-04）：登录 + 设备绑定校验（/agent/cwd 共用）——
    返回绑定 agent_id；无绑定/未登录抛 401/403（普通用户无设备=看不到本地能力，
    呼应 T39 端点角色守卫）"""
    from api.v1.auth.utils import verify_token
    from api.v1.middleware import _extract_token

    token = _extract_token(request)
    payload = verify_token(token) if token else None
    if not payload:
        raise HTTPException(status_code=401, detail="未登录")
    agent_id = _get_bound_agent_id(int(payload["user_id"]))
    if not agent_id:
        raise HTTPException(status_code=403, detail="当前账号未绑定本地智能体")
    return str(agent_id)


@router.get("/cwd")
async def agent_cwd_get(request: Request):
    """T37 C1（2026-12-04）：CC 工作目录查询（前端 cwd 条进入窗口时拉取；
    离线/超时返回 ok=False + 人话 detail，前端显示「未知目录」）"""
    agent_id = _require_bound_agent(request)
    return await query_agent_cwd(agent_id)


class SetCwdRequest(BaseModel):
    path: str


@router.post("/cwd")
async def agent_cwd_set(request: Request, req: SetCwdRequest):
    """T37 C1：CC 工作目录切换（本机 validate_target 校验系统目录/盘符根/
    主目录；成功后下一条消息起生效）。前端拿到 ok=False 显示 detail 人话。"""
    agent_id = _require_bound_agent(request)
    return await set_agent_cwd(agent_id, req.path)


class ScreenshotRequest(BaseModel):
    monitor: int = 0


@router.post("/screenshot")
async def agent_screenshot(request: Request, req: ScreenshotRequest):
    """T41（2026-12-05）：屏幕截图——Agent 页「屏幕监控」卡数据源。

    双守卫：登录 + 设备绑定（403 未绑定）。响应不落库不缓存（单次即焚）。"""
    from api.v1.auth.utils import verify_token
    from api.v1.middleware import _extract_token

    token = _extract_token(request)
    payload = verify_token(token) if token else None
    if not payload:
        raise HTTPException(status_code=401, detail="未登录")
    uid = int(payload["user_id"])
    agent_id = _get_bound_agent_id(uid)
    if not agent_id:
        raise HTTPException(status_code=403, detail="当前账号未绑定本地智能体")
    return await _screenshot_ws_call(str(agent_id), req.monitor)


class AgentRegisterRequest(BaseModel):
    install_code: str
    machine_name: str = ""


@router.post("/register")
async def register_agent(req: AgentRegisterRequest):
    """本机 Agent 安装注册：消费后台签发的安装码，返回 agent_id + agent_secret（公开路径，安装码即凭证）"""
    code = req.install_code.strip().upper()
    if not code:
        raise HTTPException(status_code=400, detail="安装码不能为空")
    try:
        from db.session import get_db, AgentDevice
        db = get_db()
        with db.session() as sess:
            dev = sess.query(AgentDevice).filter_by(install_code=code).first()
            # S3.5：两种失败统一文案与状态码（防安装码枚举 oracle 区分「不存在」与「已使用」）
            if not dev or dev.agent_secret:
                raise HTTPException(status_code=400, detail="安装码无效或已被使用")
            dev.agent_secret = secrets.token_hex(32)
            dev.machine_name = (req.machine_name or "")[:64]
            dev.last_seen = datetime.utcnow()
            sess.commit()
            logger.info("Agent 设备注册: id=%s machine=%s", dev.id, dev.machine_name)
            return {"agent_id": dev.id, "agent_secret": dev.agent_secret,
                    "machine_name": dev.machine_name}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Agent 注册失败: %s", e)
        raise HTTPException(status_code=500, detail="注册失败，请稍后重试")


def get_agent(user_id: int) -> WebSocket | None:
    """查找用户对应的在线 Agent 连接（连接查找单一事实源= get_agent_with_features）。"""
    return get_agent_with_features(user_id)[0]


def get_agent_with_features(user_id: int):
    """查找在线 Agent 连接 + 其 hello 声明的 features 集合（T30 P2-10 能力协商）。

    连接查找与 get_agent 同口径：
    1) 旧模式：agent_id == str(user_id) 的直连 Agent（JWT 鉴权，向后兼容）
    2) 机器模式：agent_devices 表里一对一绑定该用户的设备
    返回 (ws, features_set)；离线返回 (None, set())。旧 exe / claude_bridge
    不传 features 天然为空集——云端据此不生成意图决策，零感知零成本。
    """
    ws = _get_connected(str(user_id))
    agent_id = str(user_id)
    if ws is None:
        bound_id = _get_bound_agent_id(user_id)
        if bound_id:
            ws = _get_connected(bound_id)
            agent_id = bound_id
    features = set(_agent_info.get(agent_id, {}).get("features", []) or [])
    # T61（2026-12-10）：作业协议在线的新客户端无 WS——合并作业 hello features
    bound_id = _get_bound_agent_id(user_id)
    if bound_id and jobs.is_job_online(bound_id):
        hello = jobs.get_job_hello(bound_id) or {}
        features |= set(hello.get("features", []) or [])
    if ws is None:
        return None, features
    return ws, features


def _get_connected(agent_id: str) -> WebSocket | None:
    ws = _agents.get(agent_id)
    if ws and ws.client_state.name == "CONNECTED":
        return ws
    return None


async def close_all_ws():
    """T62 阶段 0（2026-12-10）优雅停机：全部 WS close 1001（离开）——
    客户端收到后走 jitter 退避重连，不误判为鉴权失败（401/403 才停）"""
    count = 0
    for aid, ws in list(_agents.items()):
        try:
            await ws.close(code=1001, reason="服务器重启")
        except Exception:
            pass
        _agents.pop(aid, None)
        count += 1
    if count:
        logger.info("优雅停机：已关闭 %d 条 WS 连接", count)


# 绑定关系缓存：user_id -> (agent_id, ts)，30s TTL（避免每次对话请求都查库）
_bind_cache: Dict[int, tuple] = {}


def _get_bound_agent_id(user_id: int) -> str | None:
    """查询该用户绑定的启用设备 id（N1 多设备：在线设备优先，否则最近活跃）"""
    now = time.time()
    hit = _bind_cache.get(user_id)
    if hit and now - hit[1] < 30:
        return hit[0]
    try:
        from db.session import get_db, AgentDevice
        db = get_db()
        with db.session() as sess:
            devs = (sess.query(AgentDevice)
                    .filter(AgentDevice.user_id == user_id, AgentDevice.enabled == 1,
                            AgentDevice.agent_secret != "")
                    .all())
            result = None
            if devs:
                # 在线设备优先（_agents 内存表）
                for dev in devs:
                    if _get_connected(str(dev.id)):
                        result = str(dev.id)
                        break
                if not result:
                    # 全部离线：选最近活跃（last_seen 最新；从未心跳按 id 最新）
                    devs_sorted = sorted(
                        devs, key=lambda d: (d.last_seen or d.create_time or datetime.min), reverse=True)
                    result = str(devs_sorted[0].id)
        _bind_cache[user_id] = (result, now)
        return result
    except Exception as e:
        logger.warning("查询设备绑定失败: %s", e)
        return None


def invalidate_bind_cache(user_id: int):
    """绑定变更后清除缓存"""
    _bind_cache.pop(user_id, None)


def _verify_agent_secret(agent_id: str, secret: str) -> bool:
    """机器模式鉴权：agent_secret 与设备表匹配且设备启用"""
    if not secret or not agent_id.isdigit():
        return False
    try:
        from db.session import get_db, AgentDevice
        db = get_db()
        with db.session() as sess:
            dev = sess.query(AgentDevice).filter_by(id=int(agent_id), enabled=1).first()
            return bool(dev) and bool(dev.agent_secret) and \
                secrets.compare_digest(dev.agent_secret, secret)
    except Exception as e:
        logger.warning("设备鉴权查询失败: %s", e)
        return False


def resolve_agent_uid(agent_id: str) -> int:
    """机器设备 → 一对一绑定的云端用户 id（vault 同步等 REST 端点用）；未绑定返回 0"""
    if not agent_id.isdigit():
        return 0
    try:
        from db.session import get_db, AgentDevice
        db = get_db()
        with db.session() as sess:
            dev = sess.query(AgentDevice).filter_by(id=int(agent_id), enabled=1).first()
            return (dev.user_id or 0) if dev else 0
    except Exception as e:
        logger.warning("设备绑定查询失败: %s", e)
        return 0


def require_agent_device(request: Request) -> str:
    """设备凭据校验统一入口（2026-10-21 清洁3）：X-Agent-Id + X-Agent-Secret 头
    → _verify_agent_secret；通过返回 agent_id，失败 401。
    四份重复校验（bridge-memory/memory/planet_sync/plan_sync）合一本。"""
    agent_id = request.headers.get("X-Agent-Id", "")
    secret = request.headers.get("X-Agent-Secret", "")
    if not _verify_agent_secret(agent_id, secret):
        raise HTTPException(status_code=401, detail="Agent 凭据无效")
    return agent_id


def require_agent_uid(request: Request) -> int:
    """设备凭据 + 一对一绑定映射 → 用户 ID（planet/plan 同步端点用）；未绑定 403"""
    agent_id = require_agent_device(request)
    uid = resolve_agent_uid(agent_id)
    if not uid:
        raise HTTPException(status_code=403, detail="设备未绑定账号")
    return uid


@router.get("/my-profile")
async def agent_my_profile(request: Request):
    """本机账号归属（2026-11-08 用户诉求：本机 Agent 连着哪个账号）：
    设备凭据鉴权 → 返回设备信息 + 绑定用户（未绑定 user=null）。
    托盘菜单「账号」项消费——只回昵称/用户名，不扩大暴露面。"""
    agent_id = require_agent_device(request)
    from db.session import get_db, AgentDevice, User
    with get_db().session() as sess:
        dev = sess.query(AgentDevice).filter_by(id=int(agent_id)).first()
        user = None
        if dev and dev.user_id:
            u = sess.query(User).filter_by(id=dev.user_id).first()
            if u:
                user = {"username": u.username, "display_name": u.display_name or u.username}
        return {"agent_id": agent_id,
                "machine_name": (dev.machine_name if dev else "") or "",
                "bound": bool(user),
                "user": user}


class AgentThemeBody(BaseModel):
    theme: str  # 'light' | 'dark'


@router.get("/billing/script-check")
async def agent_script_billing_check(request: Request, script: str = ""):
    """分析技能包计费检查（0037，2026-11-19）：本机 Agent 脚本执行前置——
    设备凭据 → 绑定用户；免费额度/余额判定与记账在此完成（见
    api/v1/script_billing.check_script_access）。"""
    uid = require_agent_uid(request)
    from api.v1.script_billing import check_script_access
    return check_script_access(uid, script[:64])


@router.get("/my-theme")
async def agent_get_theme(request: Request):
    """终端主题跟随（T2 品牌对齐，2026-11-18）：设备凭据 → 绑定用户主题
    （与网站 /auth/theme 同一 users.theme 列——网站改主题，终端下次启动
    跟随；终端 /theme 回写，网站登录时同步）"""
    uid = require_agent_uid(request)
    from db.session import get_db
    return {"theme": get_db().get_user_theme(uid)}


@router.put("/my-theme")
async def agent_put_theme(request: Request, body: AgentThemeBody):
    """终端主题回写（/theme 命令；网站同列互同步）"""
    if body.theme not in ("light", "dark"):
        raise HTTPException(status_code=400, detail="theme 必须为 light 或 dark")
    uid = require_agent_uid(request)
    from db.session import get_db
    if not get_db().update_user_theme(uid, body.theme):
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True, "theme": body.theme}


@router.post("/chat-token")
async def agent_chat_token(request: Request):
    """终端 TUI v3 云端对话通道（2026-11-12，任务 #40）：设备凭据 → 绑定用户的会话 JWT。

    终端本机没有用户登录，只有设备凭据（agent_secret，强凭证，与 my-profile 同模式）；
    换用户 JWT 后复用 /chat/* 全部端点（会话列表/历史/SSE 流）——终端成为多端第三端。
    冻结检查与密码/验证码登录同口径（C7）；track_session 不登记（设备凭据已是强凭证，
    与 Agent 桥接长令牌同豁免口径，不占浏览器登录会话数）。"""
    uid = require_agent_uid(request)
    from db.session import get_db, User
    with get_db().session() as sess:
        u = sess.query(User).filter_by(id=uid).first()
        if not u:
            raise HTTPException(status_code=403, detail="绑定账号不存在")
        if u.frozen_until and u.frozen_until > datetime.utcnow():
            days = (u.frozen_until - datetime.utcnow()).days
            raise HTTPException(status_code=403, detail=f"账号已被冻结，剩余 {days} 天")
        username, display_name, role = u.username or "", u.display_name or "", u.role or "user"
        if not display_name:
            display_name = username
    from api.v1.auth.utils import create_token
    token = create_token(uid, role=role, username=username)
    return {"token": token, "user_id": uid, "username": username,
            "display_name": display_name}


class ActivityReport(BaseModel):
    """活动上报体（O1 2026-10-26）：只收元数据——state 六态词汇 / tool 工具名 /
    message 展示文案 / detail 补充。绝不上传命令内容、文件内容、对话正文。"""
    state: str = ""      # thinking/working/attention/error/idle/sleeping
    tool: str = ""
    message: str = ""
    detail: str = ""


@router.get("/my-code")
async def my_agent_code(request: Request):
    """自服务安装码（2026-10-30，登录可见）：普通用户没有后台——下载后在此自取。
    码生成时即预绑定 user_id（本机注册后自动归属该用户，无需管理员绑定）。"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from db.session import get_db, AgentDevice
    db = get_db()
    with db.session() as sess:
        # N1（2026-11-06）：一账号多设备——设备数未达上限即可再发码（换电脑零迁移）
        from config.settings import AGENT_MAX_DEVICES_PER_USER
        bound_devs = sess.query(AgentDevice).filter(AgentDevice.user_id == uid,
                                                    AgentDevice.agent_secret != "").all()
        pending = sess.query(AgentDevice).filter(AgentDevice.user_id == uid,
                                                 AgentDevice.agent_secret == "").first()
        if pending:
            return {"code": pending.install_code, "bound": False,
                    "device_count": len(bound_devs),
                    "max_devices": AGENT_MAX_DEVICES_PER_USER,
                    "machine_names": [d.machine_name or f"设备{d.id}" for d in bound_devs],
                    "message": "请在本机 Agent 安装引导中输入该安装码"}
        if len(bound_devs) >= AGENT_MAX_DEVICES_PER_USER:
            return {"code": "", "bound": True,
                    "device_count": len(bound_devs),
                    "max_devices": AGENT_MAX_DEVICES_PER_USER,
                    "machine_names": [d.machine_name or f"设备{d.id}" for d in bound_devs],
                    "message": f"已绑定 {len(bound_devs)} 台设备（上限 {AGENT_MAX_DEVICES_PER_USER} 台）——换新电脑请先在后台解绑旧设备"}
        # 生成新码（预绑定）
        code = "YUAN-" + "-".join(secrets.token_hex(2).upper() for _ in range(3))
        sess.add(AgentDevice(install_code=code, agent_secret="", user_id=uid))
        sess.commit()
        return {"code": code, "bound": False,
                "device_count": len(bound_devs),
                "max_devices": AGENT_MAX_DEVICES_PER_USER,
                "machine_names": [d.machine_name or f"设备{d.id}" for d in bound_devs],
                "message": "请在本机 Agent 安装引导中输入该安装码"}


@router.post("/my-code")
async def reset_my_agent_code(request: Request):
    """重置安装码（2026-10-30）：生成新码并解绑旧设备（换电脑场景，旧电脑失效）"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from db.session import get_db, AgentDevice
    db = get_db()
    with db.session() as sess:
        # 解绑旧设备 + 清未用旧码
        for dev in sess.query(AgentDevice).filter(AgentDevice.user_id == uid).all():
            dev.user_id = None
        code = "YUAN-" + "-".join(secrets.token_hex(2).upper() for _ in range(3))
        sess.add(AgentDevice(install_code=code, agent_secret="", user_id=uid))
        sess.commit()
        from api.v1.agent.router import invalidate_bind_cache
        invalidate_bind_cache(uid)
        return {"code": code, "message": "新安装码已生成，旧设备已解绑（旧电脑将失效）"}


@router.get("/downloads")
async def agent_downloads(request: Request):
    """用户侧 Agent 下载清单（2026-10-30，登录可见）：全部版本 + 默认标记。
    普通用户下载入口（设置页「本地 Agent 下载」卡）消费本端点。"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from api.v1.admin.agent_devices import _load_versions
    data = _load_versions()
    return {"default_version": data.get("default_version", ""), "versions": data["versions"]}


@router.get("/download-exe")
async def agent_download_exe(request: Request, code: str = ""):
    """T2 免输码自动注册（2026-11-06）+ 企业级安装器（2026-11-07）：
    带码下载时若该版本有 setup 安装器（清单 installer 标记 + 同目录
    yuanai-agent-setup-v{版本}.exe），发安装器——文件名内嵌安装码，安装
    向导读自身文件名提取码写 install_code.txt（免输码链路第一步）；
    无安装器退回裸 exe 带码文件名（旧链路）；无码仍发裸 exe 原名（更新）。

    安全：码必须预绑定当前登录用户（my-code/后台签发时 user_id 归属）；
    文件本身是静态目录同一份，仅 Content-Disposition 文件名不同——
    不扩大暴露面（码本就一次消费）。"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    code = (code or "").strip().upper()
    from db.session import get_db, AgentDevice
    from api.v1.admin.agent_devices import _load_versions, _downloads_dir
    if code:
        with get_db().session() as sess:
            dev = sess.query(AgentDevice).filter_by(install_code=code).first()
            if not dev or (dev.user_id or 0) != uid:
                raise HTTPException(status_code=403, detail="安装码不属于当前账号")
    data = _load_versions()
    default = next((v for v in data["versions"]
                    if v["version"] == data.get("default_version")), None)
    if not default and data["versions"]:
        default = data["versions"][-1]
    if not default:
        raise HTTPException(status_code=404, detail="暂无可用版本")
    fpath = os.path.join(_downloads_dir(), "versions", default["filename"])
    if not os.path.isfile(fpath):
        raise HTTPException(status_code=404, detail="版本文件不存在")
    fname = default["filename"]
    if code:
        setup_name = default["filename"].replace("yuanai-agent-v", "yuanai-agent-setup-v", 1)
        setup_path = os.path.join(_downloads_dir(), "versions", setup_name)
        if os.path.isfile(setup_path):
            fpath = setup_path
            fname = f"yuanai-agent-setup-v{default['version']}_{code}.exe"
        else:
            fname = f"yuanai-agent-v{default['version']}_{code}.exe"
    from fastapi.responses import FileResponse
    return FileResponse(fpath, media_type="application/octet-stream",
                        filename=fname)


@router.post("/activity")
async def report_activity(req: ActivityReport, request: Request):
    """无 WS 客户端（yuancc hooks 等）的元数据活动上报——设备凭据鉴权，
    与 WS activity 事件同口径进该设备活动流；设备离线时活动仍记录展示。"""
    try:
        agent_id = require_agent_device(request)
        state = req.state.strip()[:32]
        tool = req.tool.strip()[:64]
        message = req.message.strip()[:120]
        detail = req.detail.strip()[:120]
        # message 缺省时由 state/tool 推导（六态词汇中文映射）
        if not message:
            _state_zh = {"thinking": "思考中", "working": "工具调用", "attention": "等待审批",
                         "error": "出错", "idle": "空闲", "sleeping": "休眠"}
            message = _state_zh.get(state, state or "活动")
            if tool:
                message = f"{message}: {tool}"
        acts = _rest_activities.setdefault(agent_id, [])
        acts.append({"message": message, "detail": detail, "time": time.strftime("%H:%M:%S"),
                     "ts": time.time(),  # P3-5：epoch 秒——前端算「多久前」/卡死判定
                     "source": "rest"})
        if len(acts) > 20:
            acts[:] = acts[-20:]
        return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("活动上报失败: %s", e)
        raise HTTPException(status_code=500, detail="活动上报失败")


# pending 队列单一事实源已迁入 jobs.py（T61 双协议共用）——保留模块级别名
# 兼容旧引用（测试直接 ar._pending 放事件；jobs.get_pending_queue 同一 dict 对象）
_pending = jobs._pending
_pending_owner = jobs._pending_owner


@router.websocket("/ws/agent/{agent_id}")
async def agent_ws(websocket: WebSocket, agent_id: str):
    # 在 accept 前验证凭据：JWT（旧模式）或 agent_secret（机器模式，二选一）
    # S3.3：token 优先取 Authorization 头（不落 URL/日志）；?token= 兜底保留一个版本
    from api.v1.auth.utils import verify_token
    auth = websocket.headers.get("authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    token = token or websocket.query_params.get("token", "")
    payload = verify_token(token)
    if payload:
        # 旧模式：JWT，user_id 必须等于 agent_id
        if str(payload.get("user_id", "")) != agent_id:
            await websocket.close(code=4003, reason="token 与 agent_id 不匹配")
            return
    elif _verify_agent_secret(agent_id, token):
        pass  # 机器模式：agent_secret 校验通过
    else:
        await websocket.close(code=4001, reason="token 无效或未提供")
        return

    await websocket.accept()
    _agents[agent_id] = websocket
    logger.info("Agent %s 已连接（当前在线: %d）", agent_id, len(_agents))

    # 机器模式：更新设备 last_seen
    if agent_id.isdigit():
        try:
            from db.session import get_db, AgentDevice
            db = get_db()
            with db.session() as sess:
                dev = sess.query(AgentDevice).filter_by(id=int(agent_id)).first()
                if dev:
                    dev.last_seen = datetime.utcnow()
                    sess.commit()
        except Exception:
            pass

    heartbeat_task = asyncio.create_task(_heartbeat(websocket, agent_id))

    try:
        while True:
            raw = await websocket.receive_text()
            event = json.loads(raw)
            event_type = event.get("type", "")
            request_id = event.get("request_id", "")

            if event_type == "hello":
                data = event.get("data", {})
                _agent_info[agent_id] = {
                    "agent_name": data.get("agent_name", agent_id),
                    "capabilities": data.get("capabilities", []),
                    # T30 P2-10 能力协商（2026-12-01）：features 独立键存储，
                    # 不进 capabilities（防污染前端能力标签）
                    "features": data.get("features", []) or [],
                    "last_heartbeat": time.strftime("%H:%M:%S"),
                }
                logger.info("Agent %s 注册: %s", agent_id, _agent_info[agent_id])
                continue

            if event_type == "pong":
                if agent_id in _agent_info:
                    _agent_info[agent_id]["last_heartbeat"] = time.strftime("%H:%M:%S")
                continue

            if event_type == "activity":
                # 实时活动状态
                if agent_id in _agent_info:
                    act = event.get("data", {})
                    acts = _agent_info[agent_id].setdefault("activities", [])
                    acts.append({
                        "message": act.get("message", ""),
                        "detail": act.get("detail", ""),
                        "time": time.strftime("%H:%M:%S"),
                        "ts": time.time(),  # P3-5：epoch 秒——前端算「多久前」/卡死判定
                    })
                    if len(acts) > 20:
                        acts[:] = acts[-20:]  # 只保留最近 20 条
                continue

            if event_type == "vault_sync":
                # Obsidian vault 同步状态（前端知识星球页徽标轮询展示）
                if agent_id in _agent_info:
                    _agent_info[agent_id]["vault_sync"] = event.get("data", {})
                    _agent_info[agent_id]["vault_sync_time"] = time.strftime("%H:%M:%S")
                continue

            # 把 Agent 事件投递到对应的等待队列（SSE 桥；T61 双协议共用）
            if request_id and jobs.put_pending_event(request_id, event):
                pass
            else:
                logger.debug("Agent %s 发送了无等待者的消息: %s", agent_id, event_type)
    except WebSocketDisconnect:
        logger.info("Agent %s 正常断开", agent_id)
    except Exception as e:
        logger.error("Agent %s 连接异常: %s", agent_id, e)
    finally:
        heartbeat_task.cancel()
        # 守卫式清理：仅当注册的仍是当前连接时才移除，避免旧连接断开误删新连接的 socket
        if _agents.get(agent_id) is websocket:
            _agents.pop(agent_id, None)
            _agent_info.pop(agent_id, None)
            # 清理该 agent 关联的所有 pending 请求（T61 起归属表在 jobs 模块）
            jobs.cleanup_pending_by_owner(agent_id)
            logger.info("Agent %s 已移除（当前在线: %d）", agent_id, len(_agents))


async def _heartbeat(websocket: WebSocket, agent_id: str):
    """定期发送 ping，检测 Agent 是否存活；同时刷新设备 last_seen
    （计划工具的在线判定用——此前只在连接时写一次，几十分钟后判离线）"""
    try:
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL)
            try:
                await websocket.send_json({"type": "ping"})
                if agent_id.isdigit():
                    try:
                        from db.session import get_db, AgentDevice
                        sess = get_db().Session()
                        try:
                            dev = sess.query(AgentDevice).filter_by(id=int(agent_id)).first()
                            if dev:
                                dev.last_seen = datetime.utcnow()
                                sess.commit()
                        finally:
                            sess.close()
                    except Exception:
                        pass
            except Exception:
                logger.warning("Agent %s 心跳失败，断开", agent_id)
                await websocket.close()
                break
    except asyncio.CancelledError:
        pass


async def forward_to_agent(user_id: int, chat_request: dict) -> str | None:
    """将对话请求转发给用户对应的 Agent，返回 request_id。Agent 离线返回 None。

    T61（2026-12-10）双协议分流：作业队列在线优先（新客户端）→ WS（老客户端）→
    离线返回 None。两侧共用同一 pending 队列，SSE 桥零感知。"""
    # 作业协议优先：绑定设备在作业队列窗口内在线
    bound_id = _get_bound_agent_id(user_id)
    if bound_id and jobs.is_job_online(bound_id):
        return jobs.enqueue_chat_job(int(bound_id), chat_request)

    ws = get_agent(user_id)
    if ws is None:
        return None

    request_id = chat_request.get("request_id", "")
    if not request_id:
        import uuid
        request_id = str(uuid.uuid4())
        chat_request["request_id"] = request_id

    # 预创建等待队列 + 记录归属 agent（断线清理用；机器模式 agent_id≠user_id，
    # 按 socket 反查真实 agent_id）
    get_pending_queue(request_id)
    jobs.set_pending_owner(request_id, next(
        (aid for aid, w in _agents.items() if w is ws), str(user_id)))

    try:
        await ws.send_json(chat_request)
        return request_id
    except Exception as e:
        logger.error("向 Agent 转发消息失败: %s", e)
        cleanup_pending(request_id)
        return None


async def send_stop_to_agent(user_id: int, request_id: str) -> bool:
    """B1-12 停止联动：用户中断 SSE（停止生成）时通知本地 Agent 终止该请求的脚本子进程。
    T61 双协议分流：作业队列在线 → 入队 stop_request 作业；否则走 WS。"""
    if not user_id or not request_id:
        return False
    bound_id = _get_bound_agent_id(user_id)
    if bound_id and jobs.is_job_online(bound_id):
        jobs.enqueue_job(int(bound_id), "stop_request",
                         {"request_id": request_id}, request_id)
        return True
    ws = get_agent(user_id)
    if ws is None:
        return False
    try:
        await ws.send_json({"type": "stop_request", "request_id": request_id})
        return True
    except Exception as e:
        logger.warning("向 Agent 发送停止通知失败: %s", e)
        return False


class BridgeMemoryBody(BaseModel):
    user_id: int = 0
    facts: list = []


class KnowledgeSearchBody(BaseModel):
    query: str = ""
    user_id: int = 0
    top_k: int = 5


@router.post("/knowledge/search")
def agent_knowledge_search(request: Request, body: KnowledgeSearchBody):
    """部署 Agent 的知识库检索（本地 Agent 无云端 Milvus，经 HTTP 由云端执行；
    曾直连本机 Milvus 连接重试挂死卡对话 120s，2026-10-22 改云端执行）。
    user_id 由设备绑定推导（同 plan_sync）；请求体 user_id 仅作冗余校验。"""
    uid = require_agent_uid(request)
    if body.user_id and body.user_id != uid:
        raise HTTPException(status_code=403, detail="user_id 与设备绑定不符")
    query = (body.query or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="缺少 query")
    from yuanai_core.rag import search_knowledge
    text = search_knowledge(query, top_k=max(1, min(int(body.top_k or 5), 20)), user_id=uid)
    return {"ok": True, "text": text}


class UsageUploadBody(BaseModel):
    rows: list = []


@router.post("/usage")
def agent_usage_upload(request: Request, body: UsageUploadBody):
    """部署 Agent 的用量上传（本地 Agent 无 MySQL，统筹/自动化/审核等 LLM 用量
    经 HTTP 由云端落库 token_usage；2026-10-22 补——此前部署 Agent 用量全部丢失）。

    行校验：model/purpose/source 截断，token 非负整数，单批 ≤200 行防滥用。
    T23-P0（2026-11-22 安全止血）：user_id 不再取请求体（此前任填=可给任意
    用户伪造用量/成本），强制由设备绑定推导，未绑定 403。
    """
    agent_id = require_agent_device(request)
    uid = resolve_agent_uid(agent_id)
    if not uid:
        raise HTTPException(status_code=403, detail="设备未绑定账号")
    from db.session import get_db
    rows = []
    for r in (body.rows or [])[:200]:
        if not isinstance(r, dict):
            continue
        try:
            rows.append({
                "user_id": uid,
                "model": str(r.get("model") or "")[:64],
                "purpose": str(r.get("purpose") or "chat")[:32],
                "prompt_tokens": max(int(r.get("prompt_tokens") or 0), 0),
                "completion_tokens": max(int(r.get("completion_tokens") or 0), 0),
                "total_tokens": max(int(r.get("total_tokens") or 0), 0),
                "cache_hit_tokens": max(int(r.get("cache_hit_tokens") or 0), 0),
                "source": str(r.get("source") or "agent")[:16],
            })
        except (TypeError, ValueError):
            continue
    if rows:
        get_db().add_token_usage_rows(rows)
    return {"ok": True, "added": len(rows)}


@router.post("/bridge-memory")
def bridge_memory(request: Request, body: BridgeMemoryBody):
    """CC 桥接记忆写入：Agent 凭据校验 → 对 user_id 合并事实进长期记忆。

    C2 安全修复（2026-10-29）：此前任意注册设备凭据即可对任意 user_id
    写记忆（IDOR）。现在只允许桥接专用设备（agent_id == CLAUDE_BRIDGE_AGENT_ID）
    写指定用户记忆；普通设备一律走绑定语义的 /memory 端点。
    """
    agent_id = require_agent_device(request)
    from config.settings import CLAUDE_BRIDGE_AGENT_ID
    if str(CLAUDE_BRIDGE_AGENT_ID or "") != str(agent_id):
        raise HTTPException(status_code=403, detail="仅桥接专用设备可写指定用户记忆")
    if not body.user_id or not body.facts:
        return {"ok": True, "added": 0}

    facts = [str(f)[:200] for f in body.facts[:20] if str(f).strip()]
    if not facts:
        return {"ok": True, "added": 0}

    from config.settings import MEMORY_MAX_ITEMS, MEMORY_MAX_CHARS
    from db.session import get_db
    r = get_db().merge_user_memory(body.user_id, facts, MEMORY_MAX_ITEMS, MEMORY_MAX_CHARS)
    return {"ok": True, "added": r["added"]}


class AgentMemoryBody(BaseModel):
    user_id: int = 0
    line: str = ""
    facts: list = []


@router.get("/memory")
def agent_get_memory(request: Request, user_id: int = 0):
    """本地 Agent 记忆读取（get_user_memory 工具走 HTTP；data/.yuan/ 文件存储）。

    C2 安全修复（2026-10-29）：目标用户强制为设备一对一绑定用户——
    忽略调用方传入的任意 user_id（此前 IDOR：任何设备凭据可读他人记忆）。
    """
    uid = require_agent_uid(request)
    from db.session import get_db
    memory = get_db().get_user_memory(uid)
    return {"ok": True, "memory": memory}


@router.get("/agent-memory")
def agent_get_agent_memory(request: Request, agent: str = ""):
    """本地 Agent 拉取 agent 私有层全量（T30 P1-9，2026-12-01）：
    get_agent_memory 工具的本地缓存同步源——索引 + 主题正文打包。
    agent 白名单外 400；目标用户强制设备绑定用户（同 /memory C2 口径）。"""
    uid = require_agent_uid(request)
    from yuanai_core.agent_memory import valid_agent, export_all
    agent = (agent or "orchestrator").strip()
    if not valid_agent(agent):
        raise HTTPException(status_code=400, detail="未知 agent")
    data = export_all(uid, agent)
    return {"ok": True, "agent": agent, **data}


@router.post("/memory")
def agent_add_memory(request: Request, body: AgentMemoryBody):
    """本地 Agent 记忆写入（remember_user_info 工具走 HTTP；合并语义同折叠）。

    C2 安全修复（2026-10-29）：目标用户强制为设备绑定用户（忽略 body.user_id）。
    """
    uid = require_agent_uid(request)
    if not body.facts:
        return {"ok": True, "added": 0}
    facts = [str(f)[:200] for f in body.facts[:20] if str(f).strip()]
    if not facts:
        return {"ok": True, "added": 0}
    from config.settings import MEMORY_MAX_ITEMS, MEMORY_MAX_CHARS
    from db.session import get_db
    r = get_db().merge_user_memory(uid, facts, MEMORY_MAX_ITEMS, MEMORY_MAX_CHARS)
    return {"ok": True, "added": r["added"]}


class AgentOrganizeBody(BaseModel):
    user_id: int = 0
    session_id: str = ""
    items: list = []


@router.post("/memory/organize")
def agent_organize_memory(request: Request, body: AgentOrganizeBody):
    """本地 Agent 记忆自整理（organize_user_memory 工具走 HTTP；删除护栏在 db 层）。

    C2 安全修复（2026-10-29）：目标用户强制为设备绑定用户。
    """
    uid = require_agent_uid(request)
    from db.session import get_db
    r = get_db().organize_user_memory(uid, body.items, body.session_id)
    if not r.get("ok"):
        raise HTTPException(status_code=400, detail=r.get("detail", "整理失败"))
    return {"ok": True, "deleted": r["deleted"], "total": r["total"]}


@router.delete("/memory")
def agent_delete_memory(request: Request, body: AgentMemoryBody):
    """本地 Agent 记忆删除（forget_user_info 工具走 HTTP；多条命中不误删）。

    C2 安全修复（2026-10-29）：目标用户强制为设备绑定用户。
    """
    uid = require_agent_uid(request)
    if not body.line.strip():
        raise HTTPException(status_code=400, detail="缺少 line")
    from db.session import get_db
    r = get_db().delete_user_memory_line(uid, body.line.strip())
    if r["asked_more"]:
        raise HTTPException(status_code=400, detail="匹配到多条记忆，请说得更具体")
    if r["deleted"] == 0:
        return {"ok": True, "deleted": 0}
    return {"ok": True, "deleted": r["deleted"], "memory": r["memory"]}
