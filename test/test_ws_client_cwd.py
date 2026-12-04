"""T37 C1（2026-12-04）ws_client 工作目录查询/切换分支测试

覆盖：on_cwd_query/on_cwd_set 注册；_handle_cwd 回 cwd_response 事件
（request_id 关联，云端 pending 队列收）；set 回调 ValueError → ok=False
+ detail 人话；未注册 → 本机未启用；无连接静默不抛。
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


def test_get_cwd_replies_snapshot():
    c = _client()
    c._ws = _FakeWs()
    c.on_cwd_query(lambda: {"cwd": "D:/code/proj", "is_git": True, "branch": "develop"})
    asyncio.run(c._handle_cwd({"type": "get_cwd", "request_id": "r1"}))
    assert c._ws.sent[0]["type"] == "cwd_response"
    assert c._ws.sent[0]["request_id"] == "r1"
    assert c._ws.sent[0]["data"] == {"ok": True, "cwd": "D:/code/proj",
                                     "is_git": True, "branch": "develop", "detail": ""}


def test_set_cwd_replies_new_snapshot():
    c = _client()
    c._ws = _FakeWs()
    c.on_cwd_set(lambda path: {"cwd": path, "is_git": False, "branch": ""})
    asyncio.run(c._handle_cwd({"type": "set_cwd", "request_id": "r2", "path": "D:/code/other"}))
    assert c._ws.sent[0]["data"]["ok"] is True
    assert c._ws.sent[0]["data"]["cwd"] == "D:/code/other"


def test_set_cwd_value_error_returns_detail():
    """set 回调抛 ValueError（本机 validate_target 拒绝）→ ok=False + detail 人话"""
    def reject(path):
        raise ValueError(f"不能把系统目录当作工作仓库: {path}")

    c = _client()
    c._ws = _FakeWs()
    c.on_cwd_set(reject)
    asyncio.run(c._handle_cwd({"type": "set_cwd", "request_id": "r3", "path": "C:/Windows"}))
    d = c._ws.sent[0]["data"]
    assert d["ok"] is False
    assert "系统目录" in d["detail"]


def test_cwd_no_handler_degrades():
    """未注册回调 → ok=False + 「本机未启用」人话而非报错"""
    c = _client()
    c._ws = _FakeWs()
    asyncio.run(c._handle_cwd({"type": "get_cwd", "request_id": "r4"}))
    d = c._ws.sent[0]["data"]
    assert d["ok"] is False
    assert "未启用" in d["detail"]


def test_cwd_handler_exception_degrades():
    def boom():
        raise RuntimeError("boom")

    c = _client()
    c._ws = _FakeWs()
    c.on_cwd_query(boom)
    asyncio.run(c._handle_cwd({"type": "get_cwd", "request_id": "r5"}))
    d = c._ws.sent[0]["data"]
    assert d["ok"] is False
    assert "处理失败" in d["detail"]


def test_cwd_no_connection_silent():
    """未连接（_ws None）→ 静默不抛"""
    c = _client()
    c._ws = None
    c.on_cwd_query(lambda: {"cwd": "D:/x", "is_git": False, "branch": ""})
    asyncio.run(c._handle_cwd({"type": "get_cwd", "request_id": "r6"}))
