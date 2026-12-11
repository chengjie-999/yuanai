# -*- coding: utf-8 -*-
"""T3 注销/停用兜底测试（2026-11-09）——凭据被拒停止盲重连 + 引导重新配对（零网络）

T61-C3（2026-12-10）：安装码重注册链路换成设备码配对——_inputbox_ps/
_reinstall_flow 已移除，兜底改 _on_auth_rejected → _start_pairing → 面板 ?pair 锚点。

运行：pytest test/test_tray_reinstall.py -v
"""
import asyncio
import os
import sys
import time
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))  # noqa: E402
sys.stdout.reconfigure(encoding='utf-8')

from agent import tray  # noqa: E402
from agent import ws_client as wsc  # noqa: E402
from agent.ws_client import AgentWSClient  # noqa: E402


# ---------------- WS 凭据被拒（T3 核心） ----------------

def test_ws_auth_rejected_stops_reconnect(monkeypatch):
    from websockets.exceptions import InvalidStatus

    async def main():
        w = AgentWSClient(server_url="ws://localhost", agent_id="1",
                          agent_name="t", capabilities=[])
        events = []
        w.on_auth_rejected(lambda code: events.append(code))

        async def fake_connect(*a, **k):
            raise InvalidStatus(SimpleNamespace(status_code=403))

        monkeypatch.setattr(wsc, "connect", fake_connect)
        await w.connect()  # 不无限循环：被拒后直接返回
        assert events == ["403"]
        assert w._running is False  # 停止盲重连，等重新注册

    asyncio.run(main())


def test_ws_auth_401_same_as_403(monkeypatch):
    from websockets.exceptions import InvalidStatus

    async def main():
        w = AgentWSClient(server_url="ws://localhost", agent_id="1",
                          agent_name="t", capabilities=[])
        events = []
        w.on_auth_rejected(lambda code: events.append(code))

        async def fake_connect(*a, **k):
            raise InvalidStatus(SimpleNamespace(status_code=401))

        monkeypatch.setattr(wsc, "connect", fake_connect)
        await w.connect()
        assert events == ["401"]

    asyncio.run(main())


def test_ws_handshake_5xx_not_auth_rejected(monkeypatch):
    from websockets.exceptions import InvalidStatus

    async def main():
        w = AgentWSClient(server_url="ws://localhost", agent_id="1",
                          agent_name="t", capabilities=[])
        events = []
        w.on_auth_rejected(lambda code: events.append(code))

        async def fake_connect(*a, **k):
            w._running = False  # 只模拟一轮，防重连循环挂住测试
            raise InvalidStatus(SimpleNamespace(status_code=500))

        monkeypatch.setattr(wsc, "connect", fake_connect)
        await w.connect()
        assert events == []  # 5xx 服务端问题 → 通用重连，不触发注销兜底

    asyncio.run(main())


# ---------------- 托盘兜底流程（T61-C3 设备码配对） ----------------


def _fake_pair_device(identity):
    """pair_device 打桩工厂（异步签名与 agent/pairing.py 一致）"""

    async def _fake(server_url, on_code=None):
        return identity

    return _fake


def test_auth_rejected_notify_once(monkeypatch):
    t = tray.AgentTray("ws://localhost", "1", "t")
    notes = []
    t._icon = SimpleNamespace(notify=lambda msg, title: notes.append(msg))
    started = []
    t._start_pairing = lambda: started.append(1)  # 配对循环打桩

    t._on_auth_rejected("403")
    assert t._reinstall_prompted is True
    assert any("解除关联" in n for n in notes)  # 人话通知
    assert started == [1]  # 进入设备码重新配对

    t._on_auth_rejected("403")  # 每次进程只提示一次
    assert len(notes) == 1 and len(started) == 1


def test_pairing_success_swaps_identity(monkeypatch):
    from agent import pairing
    t = tray.AgentTray("ws://localhost", "1", "t")
    notes = []
    t._icon = SimpleNamespace(notify=lambda msg, title: notes.append(msg))
    t._panel = SimpleNamespace(url="http://127.0.0.1:12345/panel")
    opened = []
    monkeypatch.setattr(tray.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(pairing, "pair_device",
                        _fake_pair_device({"agent_id": "99", "agent_secret": "s2"}))
    restarted = []
    t._restart_loops = lambda: restarted.append(1)
    t._start_side_loops = lambda: None
    t._reinstall_prompted = True  # 之前已提示过

    ok = asyncio.run(t._run_pairing())

    assert ok is True
    assert t.agent_id == "99" and t.agent_token == "s2"  # 身份已换
    assert t._pair_state["state"] == "bound"
    assert t._reinstall_prompted is False  # 配对成功复位，未来可再提示
    assert restarted == [1]  # 全循环重建（持旧 secret 的线程同换）
    assert any("配对成功" in n for n in notes)
    assert opened and opened[0].endswith("?pair")  # 自动打开面板配对卡


def test_pairing_failure_marks_error(monkeypatch):
    from agent import pairing
    t = tray.AgentTray("ws://localhost", "1", "t")
    t._icon = SimpleNamespace(notify=lambda msg, title: None)
    t._panel = SimpleNamespace(url="http://127.0.0.1:12345/panel")
    monkeypatch.setattr(tray.webbrowser, "open", lambda url: None)

    async def _boom(server_url, on_code=None):
        raise RuntimeError("配对失败测试")

    monkeypatch.setattr(pairing, "pair_device", _boom)

    ok = asyncio.run(t._run_pairing())
    assert ok is False
    assert t._pair_state["state"] == "pairing"
    assert "配对失败" in t._pair_state["error"]
