"""T36 C3（2026-12-04）/agent/commands 端点 + query_agent_commands 查询测试

覆盖：未登录 401；无绑定设备 → 空清单；本机离线 → 空清单；在线回
command_list 事件 → 清单返回 + 60s 缓存生效（第二次不重问本机）；超时降级。
零网络——_get_connected/_get_bound_agent_id/verify_token 打桩。
"""
import asyncio

import pytest

from api.v1.agent import router as ar


@pytest.fixture(autouse=True)
def _clean():
    # 缓存/队列隔离：测完清缓存，防跨用例污染
    yield
    ar._commands_cache.clear()


class _FakeWs:
    def __init__(self):
        self.sent = []

    async def send_json(self, payload):
        self.sent.append(payload)


async def _run_query(monkeypatch, reply_event=None, agent_id="42", timeout=5.0):
    """打桩 _get_connected 返回假 ws；后台 feeder 模拟云端 WS 接收循环
    （收到 list_commands 后把事件放进 pending 队列）。reply_event=None 表示
    不回填（测超时）。返回 (commands, ws.sent)"""
    ws = _FakeWs()
    monkeypatch.setattr(ar, "_get_connected", lambda aid: ws if aid == agent_id else None)

    async def feeder():
        while not ws.sent:
            await asyncio.sleep(0.01)
        rid = ws.sent[0]["request_id"]
        if reply_event is not None:
            await ar._pending[rid].put(reply_event)

    task = asyncio.create_task(feeder())
    try:
        return await ar.query_agent_commands(agent_id, timeout=timeout), ws.sent
    finally:
        task.cancel()


def test_query_offline_returns_empty(monkeypatch):
    monkeypatch.setattr(ar, "_get_connected", lambda aid: None)
    assert asyncio.run(ar.query_agent_commands("42", timeout=0.2)) == []


def test_query_online_returns_commands(monkeypatch):
    commands, sent = asyncio.run(_run_query(monkeypatch, reply_event={
        "type": "command_list", "request_id": "x",
        "data": {"commands": [
            {"name": "review", "description": "审查最近改动"},
            {"name": "help", "description": "查看全部可用命令"},
        ]},
    }))
    assert commands == [
        {"name": "review", "description": "审查最近改动"},
        {"name": "help", "description": "查看全部可用命令"},
    ]
    assert sent[0]["type"] == "list_commands"
    assert sent[0]["request_id"]  # request_id 非空（pending 关联）


def test_query_caches_for_60s(monkeypatch):
    reply = {"type": "command_list", "request_id": "x",
             "data": {"commands": [{"name": "deploy", "description": "部署"}]}}

    async def main():
        c1, sent1 = await _run_query(monkeypatch, reply_event=reply)
        # 第二次：缓存命中，不再问本机（sent 计数不变）
        c2, sent2 = await _run_query(monkeypatch, reply_event=reply)
        return c1, c2, sent1, sent2

    c1, c2, sent1, sent2 = asyncio.run(main())
    assert c1 == c2 == [{"name": "deploy", "description": "部署"}]
    assert len(sent1) == 1 and len(sent2) == 0


def test_query_timeout_degrades_empty(monkeypatch):
    commands, _ = asyncio.run(_run_query(monkeypatch, reply_event=None, timeout=0.05))
    assert commands == []


def test_endpoint_requires_login(client):
    resp = client.get("/api/v1/agent/commands")
    assert resp.status_code == 401


def test_endpoint_no_bound_device_empty(client, auth_headers, monkeypatch):
    # 真实登录 token（auth_middleware 全局鉴权 + 用户存在性校验都过）；
    # 只打桩绑定关系：无绑定设备 → 空清单
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: None)
    resp = client.get("/api/v1/agent/commands", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == {"commands": []}


def test_endpoint_passes_through_query(client, auth_headers, monkeypatch):
    """端点逻辑：JWT → 绑定设备 → query_agent_commands 透传（查询本体另有单测）"""
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "42")

    async def fake_query(agent_id, timeout=5.0):
        return [{"name": "review", "description": "审查最近改动"}]

    monkeypatch.setattr(ar, "query_agent_commands", fake_query)
    resp = client.get("/api/v1/agent/commands", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["commands"] == [{"name": "review", "description": "审查最近改动"}]
