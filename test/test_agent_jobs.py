# -*- coding: utf-8 -*-
"""T61-C1 云端作业队列测试（2026-12-10）：入队/原子认领/长轮询/流式
pending 队列/结果唤醒 RPC/超时清扫/鉴权/设备隔离/截图不落库。

DB 层打真实本地 MySQL（agent_jobs 表由迁移 0045 建）；端点鉴权 mock
_verify_agent_secret（与 test_agent_activity 同口径）。零网络。
"""
import asyncio
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from api.v1.agent import jobs
from api.v1.agent import router as ar


def _wipe_jobs():
    from db.session import get_db, AgentJob, AgentJobEvent
    db = get_db()
    with db.session() as sess:
        sess.query(AgentJobEvent).delete()
        sess.query(AgentJob).delete()
        sess.commit()


def _req(headers=None):
    return SimpleNamespace(headers=headers or {})


def _authed(monkeypatch, agent_id="42"):
    monkeypatch.setattr(ar, "require_agent_device", lambda request: agent_id)


def _job_row(job_id):
    from db.session import get_db, AgentJob
    db = get_db()
    with db.session() as sess:
        return sess.query(AgentJob).filter_by(id=job_id).first()


def _patch_job(job_id, **fields):
    from db.session import get_db, AgentJob
    db = get_db()
    with db.session() as sess:
        sess.query(AgentJob).filter_by(id=job_id).update(fields)
        sess.commit()


@pytest.fixture(autouse=True)
def _clean():
    _wipe_jobs()
    yield
    _wipe_jobs()
    jobs._job_clients.clear()
    jobs._job_hello.clear()
    jobs._job_wake.clear()
    jobs._job_futures.clear()
    jobs._pending.clear()
    jobs._pending_owner.clear()


# ── 入队 / 认领 ──────────────────────────────────────────────────────────

def test_enqueue_and_atomic_claim():
    job_id = jobs.enqueue_job(42, "get_cwd", {"op": "info"}, "r1")
    assert isinstance(job_id, int)
    job = jobs.claim_queued_job(42)
    assert job["job_id"] == job_id
    assert job["kind"] == "get_cwd"
    assert job["payload"] == {"op": "info"}
    assert job["request_id"] == "r1"
    # 已认领（taken）→ 再次认领拿不到
    assert jobs.claim_queued_job(42) is None


def test_claim_is_per_device():
    job_id = jobs.enqueue_job(42, "get_cwd", {}, "")
    assert jobs.claim_queued_job(43) is None      # 别的设备认领不了
    assert jobs.claim_queued_job(42)["job_id"] == job_id


def test_claim_fifo_order():
    first = jobs.enqueue_job(42, "stop_request", {"a": 1}, "")
    second = jobs.enqueue_job(42, "get_cwd", {"b": 2}, "")
    assert jobs.claim_queued_job(42)["job_id"] == first   # 先入先出
    assert jobs.claim_queued_job(42)["job_id"] == second


# ── 长轮询 ──────────────────────────────────────────────────────────────

def test_poll_returns_job_immediately(monkeypatch):
    _authed(monkeypatch)
    jobs.enqueue_job(42, "get_cwd", {"op": "info"}, "r1")
    resp = asyncio.run(jobs.jobs_poll(_req(), None))
    assert resp["job"]["kind"] == "get_cwd"


def test_poll_hold_then_none(monkeypatch):
    _authed(monkeypatch)
    monkeypatch.setattr(jobs, "JOB_POLL_HOLD", 0.05)
    t0 = time.time()
    resp = asyncio.run(jobs.jobs_poll(_req(), None))
    assert resp["job"] is None
    assert 0.04 <= time.time() - t0 < 1  # 挂起到窗口耗尽（不 busy-loop）


def test_poll_hello_registers_and_marks_online(monkeypatch):
    _authed(monkeypatch)
    hello = {"agent_name": "小元", "capabilities": ["analysis"],
             "features": ["cloud_intent_v1"], "machine_name": "PC1"}
    asyncio.run(jobs.jobs_poll(_req(), jobs.PollBody(hello=hello)))
    assert jobs.is_job_online("42") is True
    info = jobs.get_job_hello("42")
    assert info["agent_name"] == "小元"
    assert info["features"] == ["cloud_intent_v1"]


def test_online_window_expires():
    jobs._job_clients["42"] = time.time() - jobs.JOB_ONLINE_WINDOW - 1
    assert jobs.is_job_online("42") is False
    jobs._job_clients["42"] = time.time()
    assert jobs.is_job_online("42") is True


def test_poll_requires_device_creds(client):
    resp = client.post("/api/v1/agent/jobs/poll", json={})
    assert resp.status_code == 401


# ── 流式事件进 pending 队列 ──────────────────────────────────────────────

def test_stream_events_into_pending_and_seq(monkeypatch):
    _authed(monkeypatch)
    rid = jobs.enqueue_chat_job(42, {"prompt": "你好"})
    q = jobs.get_pending_queue(rid)
    job = jobs.claim_queued_job(42)
    body = jobs.StreamBody(events=[{"type": "token", "data": "你"},
                                   {"type": "token", "data": "好"}], seq=0)
    r = asyncio.run(jobs.jobs_stream(job["job_id"], _req(), body))
    assert r == {"accepted": 2, "seq": 2}
    assert q.get_nowait()["data"] == "你"
    assert q.get_nowait()["data"] == "好"
    assert jobs._pending_owner[rid] == "42"


def test_stream_wrong_device_404(monkeypatch):
    _authed(monkeypatch, agent_id="43")     # 以别的设备身份访问 → 404
    jobs.enqueue_chat_job(42, {"prompt": "x"})
    job = jobs.claim_queued_job(42)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        asyncio.run(jobs.jobs_stream(job["job_id"], _req(), jobs.StreamBody()))
    assert e.value.status_code == 404


def test_stream_marks_job_streaming(monkeypatch):
    _authed(monkeypatch)
    rid = jobs.enqueue_chat_job(42, {"prompt": "x"})
    job = jobs.claim_queued_job(42)
    asyncio.run(jobs.jobs_stream(job["job_id"], _req(),
                                 jobs.StreamBody(events=[{"type": "t", "data": "1"}], seq=0)))
    assert _job_row(job["job_id"]).status == "streaming"


# ── 结果唤醒 RPC ────────────────────────────────────────────────────────

def test_result_wakes_rpc_future(monkeypatch):
    _authed(monkeypatch)

    async def main():
        fut = asyncio.get_running_loop().create_future()
        rid = "rpc-r1"
        jobs._job_futures[rid] = fut
        job_id = jobs.enqueue_job(42, "get_cwd", {}, rid)
        jobs.claim_queued_job(42)
        r = await jobs.jobs_result(job_id, _req(),
                                   jobs.ResultBody(status="done",
                                                   result={"ok": True, "cwd": "D:/x"},
                                                   error=""))
        got = await asyncio.wait_for(fut, timeout=2)
        return r, got

    r, got = asyncio.run(main())
    assert r == {"ok": True}
    assert got == {"ok": True, "cwd": "D:/x"}
    # 落库校验
    from db.session import get_db, AgentJob
    db = get_db()
    with db.session() as sess:
        j = sess.query(AgentJob).filter_by(request_id="rpc-r1").first()
        assert j.status == "done"
        assert '"cwd"' in j.result


def test_agent_rpc_timeout_returns_offline_default(monkeypatch):
    """RPC 超时：返回 offline_default + 超时 detail（人话）"""
    offline = {"ok": False, "detail": "本机 Agent 离线"}

    async def main():
        return await jobs.agent_rpc("42", "get_cwd", {}, timeout=0.1,
                                    offline_default=offline)

    result = asyncio.run(main())
    assert result["ok"] is False
    assert "超时" in result["detail"]


# ── 截屏单次即焚 ────────────────────────────────────────────────────────

def test_screenshot_result_not_persisted(monkeypatch):
    _authed(monkeypatch)
    job_id = jobs.enqueue_job(42, "take_screenshot", {"monitor": 0}, "shot-1")
    jobs.claim_queued_job(42)
    r = asyncio.run(jobs.jobs_result(
        job_id, _req(),
        jobs.ResultBody(status="done", result={"ok": True, "image": "BASE64DATA"},
                        error="")))
    assert r == {"ok": True}
    row = _job_row(job_id)
    assert row.status == "done"
    assert row.result == ""      # 敏感数据不落库（单次即焚）
    assert row.finish_time is not None


# ── 超时清扫 ────────────────────────────────────────────────────────────

def test_sweep_taken_timeout():
    job_id = jobs.enqueue_job(42, "get_cwd", {}, "r1")
    jobs.claim_queued_job(42)
    _patch_job(job_id, taken_at=datetime.utcnow() - timedelta(seconds=jobs.JOB_TIMEOUT + 60))
    jobs._sweep_once()
    row = _job_row(job_id)
    assert row.status == "timeout"
    assert "超时" in row.error


def test_sweep_queued_requeue_then_give_up():
    job_id = jobs.enqueue_job(42, "get_cwd", {}, "r1")
    old = datetime.utcnow() - timedelta(seconds=jobs.JOB_TIMEOUT + 60)
    _patch_job(job_id, create_time=old)
    jobs._sweep_once()                      # 第 1 次：attempts=0 < 3 → 重置排队起点
    row = _job_row(job_id)
    assert row.status == "queued"
    assert row.create_time > old
    _patch_job(job_id, attempts=jobs.JOB_MAX_ATTEMPTS,
               create_time=datetime.utcnow() - timedelta(seconds=jobs.JOB_TIMEOUT + 60))
    jobs._sweep_once()                      # attempts 已满 → failed
    row = _job_row(job_id)
    assert row.status == "failed"
    assert "离线" in row.error


def test_sweep_cleans_finished_jobs_after_retention():
    job_id = jobs.enqueue_job(42, "get_cwd", {}, "r1")
    jobs.claim_queued_job(42)
    _patch_job(job_id, status="done",
               finish_time=datetime.utcnow() - timedelta(days=jobs.JOB_RETENTION_DAYS + 1))
    jobs._sweep_once()
    assert _job_row(job_id) is None


# ── 在线状态并入 status 清单 ────────────────────────────────────────────

def test_status_includes_job_online_device(monkeypatch):
    jobs._job_clients["42"] = time.time()
    jobs._job_hello["42"] = {"agent_name": "小元", "capabilities": ["analysis"],
                             "features": ["cloud_intent_v1"]}
    monkeypatch.setattr("api.v1.middleware._extract_token", lambda r: "t")
    monkeypatch.setattr("api.v1.auth.utils.verify_token",
                        lambda t: {"user_id": 1, "role": "admin", "username": "admin"})
    status = ar._get_agent_status(_req())
    entry = next(e for e in status if e["agent_id"] == "42")
    assert entry["online"] is True
    assert entry["agent_name"] == "小元"
    assert entry["capabilities"] == ["analysis"]


def test_get_agent_with_features_merges_job_hello(monkeypatch):
    """新客户端无 WS：ws=None 但 features 来自作业 hello（意图决策不丢）"""
    monkeypatch.setattr(ar, "_get_connected", lambda aid: None)
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "42")
    jobs._job_clients["42"] = time.time()
    jobs._job_hello["42"] = {"agent_name": "小元", "capabilities": [],
                             "features": ["cloud_intent_v1"]}
    ws, features = ar.get_agent_with_features(7)
    assert ws is None
    assert "cloud_intent_v1" in features
