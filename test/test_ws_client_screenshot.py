"""T41（2026-12-05）ws_client 屏幕截图分支测试

覆盖：on_screenshot 注册；_handle_screenshot 回 screenshot_response 事件
（request_id 关联，云端 pending 队列收）；monitor 参数透传；回调异常 →
ok=False + 人话；未注册 → 内置 screen_capture 兜底；无连接静默不抛。
"""
import asyncio
import json

from agent.ws_client import AgentWSClient


class _FakeWs:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))


def _client():
    return AgentWSClient(server_url="ws://localhost:1", agent_id="a1",
                         agent_name="测试", capabilities=["claude_code"])


SHOT = {"ok": True, "image": "data:image/jpeg;base64,AAA=", "width": 1280,
        "height": 720, "monitors": [{"index": 0, "width": 1920, "height": 1080}],
        "detail": ""}


def test_screenshot_replies_result():
    c = _client()
    c._ws = _FakeWs()
    c.on_screenshot(lambda m: dict(SHOT))
    asyncio.run(c._handle_screenshot({"type": "take_screenshot", "request_id": "r1"}))
    assert c._ws.sent[0]["type"] == "screenshot_response"
    assert c._ws.sent[0]["request_id"] == "r1"
    assert c._ws.sent[0]["data"] == SHOT


def test_screenshot_passes_monitor():
    seen = {}
    c = _client()
    c._ws = _FakeWs()
    c.on_screenshot(lambda m: seen.update(monitor=m) or dict(SHOT))
    asyncio.run(c._handle_screenshot({"type": "take_screenshot", "request_id": "r2",
                                      "monitor": 2}))
    assert seen == {"monitor": 2}


def test_screenshot_bad_monitor_defaults_zero():
    """monitor 非法（非数字）→ 默认 0 不抛"""
    seen = {}
    c = _client()
    c._ws = _FakeWs()
    c.on_screenshot(lambda m: seen.update(monitor=m) or dict(SHOT))
    asyncio.run(c._handle_screenshot({"type": "take_screenshot", "request_id": "r3",
                                      "monitor": "abc"}))
    assert seen == {"monitor": 0}


def test_screenshot_handler_exception_degrades():
    def boom(m):
        raise RuntimeError("boom")

    c = _client()
    c._ws = _FakeWs()
    c.on_screenshot(boom)
    asyncio.run(c._handle_screenshot({"type": "take_screenshot", "request_id": "r4"}))
    d = c._ws.sent[0]["data"]
    assert d["ok"] is False
    assert "截图失败" in d["detail"]


def test_screenshot_no_handler_uses_builtin(monkeypatch):
    """未注册回调 → 内置 screen_capture.capture_for_ws 兜底"""
    def fake_capture(monitor=0):
        return {"ok": True, "image": "data:image/jpeg;base64,builtin", "width": 640,
                "height": 360, "monitors": [], "detail": ""}

    monkeypatch.setattr("agent.screen_capture.capture_for_ws", fake_capture)
    c = _client()
    c._ws = _FakeWs()
    asyncio.run(c._handle_screenshot({"type": "take_screenshot", "request_id": "r5"}))
    d = c._ws.sent[0]["data"]
    assert d["ok"] is True
    assert "builtin" in d["image"]


def test_screenshot_builtin_failure_degrades(monkeypatch):
    """内置兜底失败（mss 异常）→ ok=False + 人话"""
    def fake_capture(monitor=0):
        return {"ok": False, "detail": "截图失败：显示器被占用"}

    monkeypatch.setattr("agent.screen_capture.capture_for_ws", fake_capture)
    c = _client()
    c._ws = _FakeWs()
    asyncio.run(c._handle_screenshot({"type": "take_screenshot", "request_id": "r6"}))
    d = c._ws.sent[0]["data"]
    assert d["ok"] is False
    assert "显示器被占用" in d["detail"]


def test_screenshot_no_connection_silent():
    """未连接（_ws None）→ 静默不抛"""
    c = _client()
    c._ws = None
    c.on_screenshot(lambda m: dict(SHOT))
    asyncio.run(c._handle_screenshot({"type": "take_screenshot", "request_id": "r7"}))
