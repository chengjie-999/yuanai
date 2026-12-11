"""T61 云边连接 v2（2026-12-10）云端作业队列：本地 Agent 长轮询取活（GitHub runner 同款）。

设计（方案 plans/cloud-local-connection-v2-2026-12.md）：
- 云端入队 enqueue_job（agent_jobs 表）→ 本地 poll 取活 → claim（原子认领）→
  执行 → stream（流式分块回传，SSE 实时读内存队列 + agent_job_events 持久层）/
  result（非流式结果，唤醒 Future 等待者）
- 简单：一张作业表 + 四个端点；稳定：离线=排队（10 分钟超时自动失败、attempts≥3
  放弃）、每次轮询即存活证明（无心跳/半开 TCP）；独立：契约=作业 schema，
  kind 枚举替代 WS 消息类型，加新能力只动 payload
- 与 WS 并存过渡：老客户端走 WS，新客户端走作业队列（云端按在线状态自动分流）
"""

import asyncio
import json
import logging
import secrets
import time
from datetime import datetime, timedelta
from typing import Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent/jobs", tags=["agent"])

JOB_POLL_HOLD = 45.0        # 长轮询挂起时长（s，GitHub 50s 同款口径）
JOB_ONLINE_WINDOW = 60.0    # 最近一次 poll/stream/result 距现在 < 60s 视为在线
JOB_TIMEOUT = 600.0         # 作业超时（10 分钟，taken/streaming 未完成自动失败）
JOB_MAX_ATTEMPTS = 3        # 排队超时重排上限（GitHub 3 次同款口径）
JOB_RETENTION_DAYS = 7      # done/failed/timeout 保留 7 天后清理（防表无限增长）
EVENT_DATA_CAP = 64 * 1024  # 单条流式事件落库截断上限（全链路截断纪律 #3）
STREAM_FLUSH_INTERVAL = 0.5  # 流式事件批量落库间隔（s）

# device_id(str) → 最近存活时间戳（poll/stream/result 均刷新，替代心跳）
_job_clients: Dict[str, float] = {}
# device_id(str) → hello 注册信息（agent_name/capabilities/features）
_job_hello: Dict[str, dict] = {}
# device_id(str) → asyncio.Event（新作业入队唤醒长轮询；跨进程场景靠轮询兜底）
_job_wake: Dict[str, asyncio.Event] = {}
# request_id → asyncio.Future（非流式 RPC 等待结果）
_job_futures: Dict[str, asyncio.Future] = {}
# request_id → asyncio.Queue（流式事件实时通道：SSE 桥读；WS 路径同用）
_pending: Dict[str, asyncio.Queue] = {}
# request_id → agent_id（断线/清理按归属）
_pending_owner: Dict[str, str] = {}


# ── pending 队列（从 agent/router.py 迁入，双协议共用）──────────────────

def get_pending_queue(request_id: str) -> asyncio.Queue:
    """为指定 request_id 获取或创建等待队列"""
    if request_id not in _pending:
        _pending[request_id] = asyncio.Queue()
    return _pending[request_id]


def cleanup_pending(request_id: str):
    """清理已完成请求的队列"""
    _pending.pop(request_id, None)
    _pending_owner.pop(request_id, None)


def put_pending_event(request_id: str, event: dict) -> bool:
    """把事件投递给等待队列（有等待者才投，返回是否有等待者）"""
    q = _pending.get(request_id)
    if q is not None:
        q.put_nowait(event)
        return True
    return False


def set_pending_owner(request_id: str, owner: str):
    """登记 pending 请求归属（断线清理按归属）"""
    _pending_owner[request_id] = owner


def cleanup_pending_by_owner(owner: str):
    """断线时清理该归属方的全部 pending（WS 路径沿用）"""
    stale = [rid for rid, a in list(_pending_owner.items())
             if a == owner and rid in _pending]
    for rid in stale:
        cleanup_pending(rid)


# ── 在线状态与 hello ────────────────────────────────────────────────────

def is_job_online(agent_id: str) -> bool:
    """作业协议在线判定：最近 poll/stream/result 在窗口内"""
    last = _job_clients.get(agent_id, 0)
    return (time.time() - last) < JOB_ONLINE_WINDOW


def get_job_hello(agent_id: str) -> Optional[dict]:
    return _job_hello.get(agent_id)


def _touch(agent_id: str):
    _job_clients[agent_id] = time.time()


def _wake(device_id: str):
    evt = _job_wake.get(device_id)
    if evt is not None:
        evt.set()


def _db_now():
    return datetime.utcnow()


# ── 入队 / 认领 ─────────────────────────────────────────────────────────

def enqueue_job(device_id, kind: str, payload: dict, request_id: str = "") -> int:
    """云端入队：持久化 + 唤醒该设备长轮询。返回 job 行 id。"""
    from db.session import get_db, AgentJob
    db = get_db()
    with db.session() as sess:
        job = AgentJob(
            device_id=int(device_id),
            kind=kind,
            payload=json.dumps(payload, ensure_ascii=False),
            request_id=request_id or "",
        )
        sess.add(job)
        sess.commit()
        job_id = job.id
    _wake(str(device_id))
    logger.info("作业入队 job=%s device=%s kind=%s", job_id, device_id, kind)
    return job_id


def claim_queued_job(device_id: int) -> Optional[dict]:
    """原子认领最早的 queued 作业（行锁防双取；GitHub acquirejob 同款）"""
    from db.session import get_db, AgentJob
    db = get_db()
    try:
        with db.session() as sess:
            job = (sess.query(AgentJob)
                   .filter_by(device_id=int(device_id), status="queued")
                   .order_by(AgentJob.id)
                   .with_for_update()
                   .first())
            if job is None:
                return None
            job.status = "taken"
            job.attempts = (job.attempts or 0) + 1
            job.taken_at = _db_now()
            sess.commit()
            return {
                "job_id": job.id,
                "kind": job.kind,
                "payload": json.loads(job.payload) if job.payload else {},
                "request_id": job.request_id,
            }
    except Exception as e:
        logger.error("认领作业失败: %s", e)
        return None


# ── 非流式 RPC（云端发起、等结果）──────────────────────────────────────

def agent_rpc(agent_id: str, kind: str, payload: dict, timeout: float,
              offline_default: dict) -> dict:
    """作业协议 RPC：入队 + Future 等结果。超时返回 offline_default 同款人话。"""
    request_id = f"{kind}-{secrets.token_hex(8)}"
    loop = asyncio.get_running_loop()
    fut = loop.create_future()
    _job_futures[request_id] = fut
    enqueue_job(agent_id, kind, payload, request_id)
    return _await_rpc(agent_id, request_id, fut, timeout, offline_default)


async def _await_rpc(agent_id, request_id, fut, timeout, offline_default) -> dict:
    try:
        result = await asyncio.wait_for(fut, timeout=timeout)
        return result if isinstance(result, dict) else offline_default
    except asyncio.TimeoutError:
        return dict(offline_default, detail=f"本机 Agent 响应超时（{int(timeout)}s）")
    finally:
        _job_futures.pop(request_id, None)


def enqueue_chat_job(device_id: int, chat_request: dict) -> str:
    """流式对话作业入队：预建 pending 队列（SSE 桥读）+ 归属登记，返回 request_id"""
    request_id = chat_request.get("request_id", "") or f"chat-{secrets.token_hex(8)}"
    chat_request["request_id"] = request_id
    get_pending_queue(request_id)
    _pending_owner[request_id] = str(device_id)
    enqueue_job(device_id, "chat_request", chat_request, request_id)
    return request_id


# ── 端点 ────────────────────────────────────────────────────────────────

class PollBody(BaseModel):
    hello: Optional[dict] = None


class StreamBody(BaseModel):
    events: list = []
    seq: int = 0


class ResultBody(BaseModel):
    status: str = "done"        # done | failed
    result: dict = {}
    error: str = ""


@router.post("/poll")
async def jobs_poll(request: Request, body: PollBody = None):
    """本地 Agent 长轮询取活：有活立即返回，无活挂起至 JOB_POLL_HOLD。
    每次轮询即存活证明（刷新在线时间戳 + last_seen + hello 注册）。"""
    from api.v1.agent.router import require_agent_device
    agent_id = require_agent_device(request)
    _touch(agent_id)

    if body is not None and isinstance(body.hello, dict):
        hello = body.hello
        _job_hello[agent_id] = {
            "agent_name": str(hello.get("agent_name") or f"设备{agent_id}"),
            "capabilities": list(hello.get("capabilities") or []),
            "features": list(hello.get("features") or []),
        }
        _touch_last_seen(agent_id, hello.get("machine_name") or "")

    evt = _job_wake.setdefault(agent_id, asyncio.Event())
    deadline = time.time() + JOB_POLL_HOLD
    while True:
        job = claim_queued_job(int(agent_id))
        if job is not None:
            evt.clear()
            return {"job": job}
        remain = deadline - time.time()
        if remain <= 0:
            evt.clear()
            return {"job": None}
        try:
            await asyncio.wait_for(evt.wait(), timeout=min(remain, 5.0))
        except asyncio.TimeoutError:
            pass  # 周期性复查 DB（跨进程入队兜底）
        evt.clear()


@router.post("/{job_id}/stream")
async def jobs_stream(job_id: int, request: Request, body: StreamBody):
    """流式作业分块回传：事件进内存 pending 队列（SSE 实时读）+ 批量落库。
    返回后续 seq 期望值。"""
    from api.v1.agent.router import require_agent_device
    agent_id = require_agent_device(request)
    _touch(agent_id)
    job = _get_owned_job(job_id, agent_id)
    if job is None:
        raise HTTPException(status_code=404, detail="作业不存在或不属于本设备")

    events = list(body.events or [])[:100]
    for ev in events:
        if not isinstance(ev, dict):
            continue
        put_pending_event(job["request_id"], ev)
        _persist_event(job_id, body.seq, ev)
    if events:
        _mark_status(job_id, "streaming")
    return {"accepted": len(events), "seq": body.seq + len(events)}


@router.post("/{job_id}/result")
async def jobs_result(job_id: int, request: Request, body: ResultBody):
    """非流式作业结果回传（流式作业收尾也走这里）：落 result/error + 唤醒 Future"""
    from api.v1.agent.router import require_agent_device
    agent_id = require_agent_device(request)
    _touch(agent_id)
    job = _get_owned_job(job_id, agent_id)
    if job is None:
        raise HTTPException(status_code=404, detail="作业不存在或不属于本设备")

    status = "done" if body.status == "done" else "failed"
    # 截屏=屏幕全部内容敏感数据，单次即焚：只记状态不落 result（T41 口径）
    _finish_job(job_id, status, body.error,
                None if job["kind"] == "take_screenshot" else body.result)
    fut = _job_futures.pop(job["request_id"], None)
    if fut is not None and not fut.done():
        result = body.result if isinstance(body.result, dict) else {}
        if body.error:
            result = dict(result, ok=False, detail=body.error)
        fut.set_result(result)
    return {"ok": True}


# ── 内部工具 ────────────────────────────────────────────────────────────

def _get_owned_job(job_id: int, agent_id: str) -> Optional[dict]:
    from db.session import get_db, AgentJob
    db = get_db()
    try:
        with db.session() as sess:
            job = sess.query(AgentJob).filter_by(id=int(job_id)).first()
            if job is None or str(job.device_id) != agent_id:
                return None
            return {"device_id": job.device_id, "request_id": job.request_id,
                    "kind": job.kind, "status": job.status}
    except Exception as e:
        logger.error("查询作业失败: %s", e)
        return None


def _mark_status(job_id: int, status: str):
    from db.session import get_db, AgentJob
    db = get_db()
    try:
        with db.session() as sess:
            job = sess.query(AgentJob).filter_by(id=int(job_id)).first()
            if job and job.status in ("taken", "streaming"):
                job.status = status
                sess.commit()
    except Exception as e:
        logger.error("更新作业状态失败: %s", e)


def _finish_job(job_id: int, status: str, error: str, result):
    """作业收尾；result 为 None 时只记状态（敏感数据单次即焚用）"""
    from db.session import get_db, AgentJob
    db = get_db()
    try:
        with db.session() as sess:
            job = sess.query(AgentJob).filter_by(id=int(job_id)).first()
            if job:
                job.status = status
                job.error = (error or "")[:500]
                if result is not None:
                    job.result = json.dumps(result, ensure_ascii=False)[:20000]
                job.finish_time = _db_now()
                sess.commit()
    except Exception as e:
        logger.error("作业收尾失败: %s", e)


def _persist_event(job_id: int, seq: int, event: dict):
    from db.session import get_db, AgentJobEvent
    db = get_db()
    try:
        data = json.dumps(event, ensure_ascii=False)[:EVENT_DATA_CAP]
        with db.session() as sess:
            sess.add(AgentJobEvent(job_id=int(job_id), seq=int(seq), data=data))
            sess.commit()
    except Exception as e:
        logger.error("流式事件落库失败: %s", e)


def _touch_last_seen(agent_id: str, machine_name: str):
    from db.session import get_db, AgentDevice
    db = get_db()
    try:
        with db.session() as sess:
            dev = sess.query(AgentDevice).filter_by(id=int(agent_id)).first()
            if dev:
                dev.last_seen = _db_now()
                if machine_name and not dev.machine_name:
                    dev.machine_name = machine_name[:64]
                sess.commit()
    except Exception:
        pass


# ── 超时清扫（后台任务）────────────────────────────────────────────────

async def job_sweeper():
    """周期清扫：taken/streaming 超时 → timeout；queued 超时 → 重排队（≤3 次）
    或 failed；终态作业保留 7 天后连同事件清理（防表无限增长）。
    T61-C3：每 30 分钟顺带清过期配对行（防 init 刷行累积）。"""
    tick = 0
    while True:
        try:
            _sweep_once()
        except Exception as e:
            logger.error("作业清扫异常: %s", e)
        tick += 1
        if tick % 30 == 0:
            try:
                from api.v1.agent.pairing import sweep_stale_pair_rows
                sweep_stale_pair_rows()
            except Exception as e:
                logger.warning("配对行清理失败: %s", e)
        await asyncio.sleep(60)


def _sweep_once():
    from db.session import get_db, AgentJob, AgentJobEvent
    db = get_db()
    now = _db_now()
    try:
        with db.session() as sess:
            # 执行中超时：10 分钟未完成
            stale = (sess.query(AgentJob)
                     .filter(AgentJob.status.in_(["taken", "streaming"]),
                             AgentJob.taken_at < now - timedelta(seconds=JOB_TIMEOUT))
                     .all())
            for job in stale:
                job.status = "timeout"
                job.error = "本机 Agent 执行超时（10 分钟）"
                job.finish_time = now
                sess.commit()

            # 排队超时：未认领 10 分钟 → 重排队或放弃
            queued = (sess.query(AgentJob)
                      .filter(AgentJob.status == "queued",
                              AgentJob.create_time < now - timedelta(seconds=JOB_TIMEOUT))
                      .all())
            for job in queued:
                if (job.attempts or 0) < JOB_MAX_ATTEMPTS:
                    job.create_time = now  # 重置排队起点，等下一轮认领
                    sess.commit()
                else:
                    job.status = "failed"
                    job.error = "本机 Agent 长时间离线，作业已放弃"
                    job.finish_time = now
                    sess.commit()

            # 终态保留期清理
            cutoff = now - timedelta(days=JOB_RETENTION_DAYS)
            finished = (sess.query(AgentJob)
                        .filter(AgentJob.status.in_(["done", "failed", "timeout"]),
                                AgentJob.finish_time < cutoff)
                        .all())
            for job in finished:
                sess.query(AgentJobEvent).filter_by(job_id=job.id).delete()
                sess.delete(job)
                sess.commit()
            if finished:
                logger.info("作业表清理 %d 条过期终态作业", len(finished))
    except Exception as e:
        logger.error("作业清扫失败: %s", e)
