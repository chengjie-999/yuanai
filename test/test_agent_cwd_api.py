"""T37 C1（2026-12-04）/agent/cwd 端点 + query/set 查询测试

覆盖：未登录 401；无绑定设备 403；本机离线 → ok=False + 人话；在线回
cwd_response 事件 → 快照返回 + 60s 缓存生效；超时降级；POST 设置透传。
零网络——_get_connected/_get_bound_agent_id/verify_token 打桩。
"""
import asyncio

import pytest

from api.v1.agent import router as ar


@pytest.fixture(autouse=True)
def _clean():
    # 缓存/队列隔离：测完清缓存，防跨用例污染
    yield
    ar._cwd_cache.clear()


class _FakeWs:
    def __init__(self):
        self.sent = []

    async def send_json(self, payload):
        self.sent.append(payload)


async def _run_call(monkeypatch, msg, reply_data=None, agent_id="42", timeout=5.0):
    """打桩 _get_connected 返回假 ws；后台 feeder 把 cwd_response 放进 pending
    队列。reply_data=None 表示不回填（测超时）。返回 (snap, ws.sent)"""
    ws = _FakeWs()
    monkeypatch.setattr(ar, "_get_connected", lambda aid: ws if aid == agent_id else None)

    async def feeder():
        while not ws.sent:
            await asyncio.sleep(0.01)
        rid = ws.sent[0]["request_id"]
        if reply_data is not None:
            event = {"type": "cwd_response", "request_id": rid, "data": reply_data}
            await ar._pending[rid].put(event)

    task = asyncio.create_task(feeder())
    try:
        return await ar._cwd_ws_call(agent_id, msg, timeout=timeout), ws.sent
    finally:
        task.cancel()


async def _run_query(monkeypatch, reply_data=None, agent_id="42", timeout=5.0):
    """公共查询链路：feeder 回填后调 query_agent_cwd（缓存写入也走真实现）"""
    ws = _FakeWs()
    monkeypatch.setattr(ar, "_get_connected", lambda aid: ws if aid == agent_id else None)

    async def feeder():
        while not ws.sent:
            await asyncio.sleep(0.01)
        if reply_data is not None:
            rid = ws.sent[0]["request_id"]
            event = {"type": "cwd_response", "request_id": rid, "data": reply_data}
            await ar._pending[rid].put(event)

    task = asyncio.create_task(feeder())
    try:
        return await ar.query_agent_cwd(agent_id, timeout=timeout), ws.sent
    finally:
        task.cancel()


async def _run_set(monkeypatch, path, reply_data, agent_id="42", timeout=8.0):
    """公共切换链路：feeder 回填后调 set_agent_cwd（成功写缓存也走真实现）"""
    ws = _FakeWs()
    monkeypatch.setattr(ar, "_get_connected", lambda aid: ws if aid == agent_id else None)

    async def feeder():
        while not ws.sent:
            await asyncio.sleep(0.01)
        rid = ws.sent[0]["request_id"]
        event = {"type": "cwd_response", "request_id": rid, "data": reply_data}
        await ar._pending[rid].put(event)

    task = asyncio.create_task(feeder())
    try:
        return await ar.set_agent_cwd(agent_id, path, timeout=timeout), ws.sent
    finally:
        task.cancel()


SNAP = {"ok": True, "cwd": "D:/code/yuanai", "is_git": True,
        "branch": "develop", "detail": ""}


def test_ws_call_offline_returns_human_detail(monkeypatch):
    monkeypatch.setattr(ar, "_get_connected", lambda aid: None)
    snap = asyncio.run(ar._cwd_ws_call("42", {"type": "get_cwd"}, timeout=0.2))
    assert snap["ok"] is False
    assert snap["detail"] == "本机 Agent 离线"


def test_ws_call_online_returns_snapshot(monkeypatch):
    snap, sent = asyncio.run(_run_call(monkeypatch, {"type": "get_cwd"},
                                       reply_data=dict(SNAP)))
    assert snap == SNAP
    assert sent[0]["type"] == "get_cwd"
    assert sent[0]["request_id"].startswith("cwd-")


def test_ws_call_timeout_degrades(monkeypatch):
    snap, _ = asyncio.run(_run_call(monkeypatch, {"type": "get_cwd"},
                                    reply_data=None, timeout=0.05))
    assert snap["ok"] is False
    assert "超时" in snap["detail"]


def test_query_caches_for_60s(monkeypatch):
    async def main():
        c1, sent1 = await _run_query(monkeypatch, reply_data=dict(SNAP))
        c2, sent2 = await _run_query(monkeypatch, reply_data=dict(SNAP))
        return c1, c2, sent1, sent2

    c1, c2, sent1, sent2 = asyncio.run(main())
    assert c1 == c2 == SNAP
    assert len(sent1) == 1 and len(sent2) == 0  # 第二次缓存命中，不再问本机


def test_query_timeout_degrades(monkeypatch):
    snap, _ = asyncio.run(_run_query(monkeypatch, reply_data=None, timeout=0.05))
    assert snap["ok"] is False
    assert "超时" in snap["detail"]


def test_set_cwd_success_refreshes_cache(monkeypatch):
    new_snap = {"ok": True, "cwd": "D:/code/other", "is_git": False,
                "branch": "", "detail": ""}

    async def main():
        snap, sent = await _run_set(monkeypatch, "D:/code/other", dict(new_snap))
        cached = await ar.query_agent_cwd("42")
        return snap, sent, cached

    snap, sent, cached = asyncio.run(main())
    assert snap == new_snap
    assert sent[0]["type"] == "set_cwd"
    assert sent[0]["path"] == "D:/code/other"
    # 成功后缓存即时生效（后续 query 直接命中，不再问本机）
    assert cached == new_snap


def test_set_cwd_rejection_not_cached(monkeypatch):
    """本机拒绝（ok=False）→ 不写缓存（后续 query 仍会问本机）"""
    reject = {"ok": False, "cwd": "", "is_git": False, "branch": "",
              "detail": "不能把系统目录当作工作仓库: C:\\Windows"}

    async def fake_ws_call(agent_id, msg, timeout=8.0):
        return dict(reject)

    monkeypatch.setattr(ar, "_cwd_ws_call", fake_ws_call)

    async def main():
        snap = await ar.set_agent_cwd("42", "C:/Windows", timeout=8.0)
        return snap, "42" in ar._cwd_cache

    snap, cached = asyncio.run(main())
    assert snap["ok"] is False
    assert cached is False


def test_endpoint_get_requires_login(client):
    resp = client.get("/api/v1/agent/cwd")
    assert resp.status_code == 401


def test_endpoint_no_bound_agent_403(client, auth_headers, monkeypatch):
    """真实登录 token 但账号无绑定设备 → 403（T39：普通用户看不到本地能力）"""
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: None)
    resp = client.get("/api/v1/agent/cwd", headers=auth_headers)
    assert resp.status_code == 403
    assert "未绑定" in resp.json()["detail"]


def test_endpoint_get_passes_through(client, auth_headers, monkeypatch):
    """端点逻辑：JWT → 绑定设备 → query_agent_cwd 透传（查询本体另有单测）"""
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "42")

    async def fake_query(agent_id, timeout=5.0):
        return dict(SNAP)

    monkeypatch.setattr(ar, "query_agent_cwd", fake_query)
    resp = client.get("/api/v1/agent/cwd", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == SNAP


def test_endpoint_post_passes_through(client, auth_headers, monkeypatch):
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "42")
    captured = {}

    async def fake_set(agent_id, path, timeout=8.0):
        captured["agent_id"], captured["path"] = agent_id, path
        return {"ok": True, "cwd": path, "is_git": False, "branch": "", "detail": ""}

    monkeypatch.setattr(ar, "set_agent_cwd", fake_set)
    resp = client.post("/api/v1/agent/cwd", headers=auth_headers,
                       json={"path": "D:/code/yuanai"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert captured == {"agent_id": "42", "path": "D:/code/yuanai"}
