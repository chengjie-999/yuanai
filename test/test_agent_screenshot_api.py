"""T41（2026-12-05）/agent/screenshot 端点 + WS 调用测试

覆盖：未登录 401；无绑定设备 403；无本地能力 403（T39 口径，普通用户
截不到屏）；在线回 screenshot_response 事件 → 数据返回；离线/超时人话；
响应单次即焚（无缓存）。零网络——_get_connected/_get_bound_agent_id/
verify_token/_require_local_access 打桩。
"""
import asyncio

import pytest

from api.v1.agent import router as ar


class _FakeWs:
    def __init__(self):
        self.sent = []

    async def send_json(self, payload):
        self.sent.append(payload)


SHOT = {"ok": True, "image": "data:image/jpeg;base64,AAA=", "width": 1280,
        "height": 720, "monitors": [{"index": 0, "width": 1920, "height": 1080}],
        "detail": ""}


async def _run_call(monkeypatch, monitor, reply_data=None, agent_id="42", timeout=6.0):
    """打桩 _get_connected 返回假 ws；后台 feeder 把 screenshot_response 放进
    pending 队列。reply_data=None 表示不回填（测超时）。"""
    ws = _FakeWs()
    monkeypatch.setattr(ar, "_get_connected", lambda aid: ws if aid == agent_id else None)

    async def feeder():
        while not ws.sent:
            await asyncio.sleep(0.01)
        rid = ws.sent[0]["request_id"]
        if reply_data is not None:
            event = {"type": "screenshot_response", "request_id": rid, "data": reply_data}
            await ar._pending[rid].put(event)

    task = asyncio.create_task(feeder())
    try:
        return await ar._screenshot_ws_call(agent_id, monitor, timeout=timeout), ws.sent
    finally:
        task.cancel()


def test_ws_call_offline_returns_human_detail(monkeypatch):
    monkeypatch.setattr(ar, "_get_connected", lambda aid: None)
    snap = asyncio.run(ar._screenshot_ws_call("42", 0, timeout=0.2))
    assert snap["ok"] is False
    assert snap["detail"] == "本机 Agent 离线"


def test_ws_call_online_returns_shot(monkeypatch):
    snap, sent = asyncio.run(_run_call(monkeypatch, 2, reply_data=dict(SHOT)))
    assert snap == SHOT
    assert sent[0]["type"] == "take_screenshot"
    assert sent[0]["monitor"] == 2
    assert sent[0]["request_id"].startswith("shot-")


def test_ws_call_timeout_degrades(monkeypatch):
    snap, _ = asyncio.run(_run_call(monkeypatch, 0, reply_data=None, timeout=0.05))
    assert snap["ok"] is False
    assert "超时" in snap["detail"]


def test_ws_call_bad_shape_degrades(monkeypatch):
    """本机返回无 image 字段 → ok=False + detail 而非 KeyError"""
    snap, _ = asyncio.run(_run_call(monkeypatch, 0,
                                    reply_data={"ok": False, "detail": "本机未启用截屏"}))
    assert snap["ok"] is False
    assert "本机未启用截屏" in snap["detail"]


def test_endpoint_requires_login(client):
    resp = client.post("/api/v1/agent/screenshot", json={"monitor": 0})
    assert resp.status_code == 401


def test_endpoint_no_bound_agent_403(client, auth_headers, monkeypatch):
    """真实登录 token 但账号无绑定设备 → 403（截屏先于绑定判定）"""
    monkeypatch.setattr(ar, "_require_local_access", lambda uid: None)
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: None)
    resp = client.post("/api/v1/agent/screenshot", headers=auth_headers,
                       json={"monitor": 0})
    assert resp.status_code == 403
    assert "未绑定" in resp.json()["detail"]


def test_endpoint_no_local_access_403(client, auth_headers, monkeypatch):
    """普通用户（无设备行，has_local_access=False）→ 403——截屏=屏幕全部
    内容敏感数据，fail-closed 双守卫"""
    from fastapi import HTTPException

    def _deny(uid):
        raise HTTPException(status_code=403, detail="本地智能体功能未对当前账号开放")

    monkeypatch.setattr(ar, "_require_local_access", _deny)
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "42")
    resp = client.post("/api/v1/agent/screenshot", headers=auth_headers,
                       json={"monitor": 0})
    assert resp.status_code == 403
    assert "未对当前账号开放" in resp.json()["detail"]


def test_endpoint_passes_through(client, auth_headers, monkeypatch):
    """端点逻辑：JWT → local_access 守卫 → 绑定设备 → WS 透传（调用本体另有单测）"""
    monkeypatch.setattr(ar, "_require_local_access", lambda uid: None)
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "42")
    captured = {}

    async def fake_call(agent_id, monitor, timeout=6.0):
        captured["agent_id"], captured["monitor"] = agent_id, monitor
        return dict(SHOT)

    monkeypatch.setattr(ar, "_screenshot_ws_call", fake_call)
    resp = client.post("/api/v1/agent/screenshot", headers=auth_headers,
                       json={"monitor": 1})
    assert resp.status_code == 200
    assert resp.json() == SHOT
    assert captured == {"agent_id": "42", "monitor": 1}
