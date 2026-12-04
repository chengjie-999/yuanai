"""T36 C3（2026-12-04）ws_client 斜杠命令清单分支测试

覆盖：on_list_commands 注册；_handle_list_commands 回 command_list 事件
（request_id 关联，云端 pending 队列收）；回调异常/未注册 → 空清单；
无连接静默不抛。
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
                         agent_name="测试", capabilities=["script_analysis"])


def test_list_commands_replies_with_request_id():
    c = _client()
    c._ws = _FakeWs()
    c.on_list_commands(lambda: [
        {"name": "review", "description": "审查最近改动"},
        {"name": "help", "description": "查看全部可用命令"},
    ])
    asyncio.run(c._handle_list_commands({"type": "list_commands", "request_id": "r1"}))
    assert c._ws.sent[0]["type"] == "command_list"
    assert c._ws.sent[0]["request_id"] == "r1"
    assert c._ws.sent[0]["data"]["commands"] == [
        {"name": "review", "description": "审查最近改动"},
        {"name": "help", "description": "查看全部可用命令"},
    ]


def test_list_commands_no_handler_empty_list():
    """未注册回调（旧云端问新版之外的组合）→ 空清单而非报错"""
    c = _client()
    c._ws = _FakeWs()
    asyncio.run(c._handle_list_commands({"request_id": "r1"}))
    assert c._ws.sent[0]["data"]["commands"] == []


def test_list_commands_handler_exception_degrades_empty():
    def boom():
        raise RuntimeError("boom")

    c = _client()
    c._ws = _FakeWs()
    c.on_list_commands(boom)
    asyncio.run(c._handle_list_commands({"request_id": "r1"}))
    assert c._ws.sent[0]["data"]["commands"] == []


def test_list_commands_no_connection_silent():
    """未连接（_ws None）→ 静默不抛"""
    c = _client()
    c._ws = None
    c.on_list_commands(lambda: [{"name": "x", "description": "y"}])
    asyncio.run(c._handle_list_commands({"request_id": "r1"}))
