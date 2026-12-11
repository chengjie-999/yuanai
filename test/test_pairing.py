# -*- coding: utf-8 -*-
"""T61-C3 本地设备码配对测试（2026-12-10）：pair_device 主流程——init 显示码
→ poll 轮询 → bound 落盘身份；expired 自动换新码；网络失败退避重试。
零网络——_post_json 打桩、save_identity 打桩、sleep 打桩（提速）。"""
import asyncio

import pytest

from agent import pairing as lp
from agent import main as agent_main


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    """sleep 打桩：记录调用但立即返回（退避/轮询间隔不拖慢测试）"""
    calls = []
    async def _fake_sleep(seconds):
        calls.append(seconds)
    monkeypatch.setattr(lp.asyncio, "sleep", _fake_sleep)
    return calls


@pytest.fixture(autouse=True)
def _no_save(monkeypatch):
    saved = {}
    monkeypatch.setattr(agent_main, "save_identity", lambda identity: saved.update(identity) or identity)
    return saved


def _scripted(sequence):
    """sequence: [(exception|None, response_dict)] 按调用顺序弹出"""
    seq = list(sequence)

    def _post(url, payload, timeout=None):
        exc, resp = seq.pop(0)
        if exc is not None:
            raise exc
        return resp

    return _post


def _run(pair_coro):
    return asyncio.run(pair_coro)


def test_pair_full_flow_init_poll_bound(monkeypatch):
    codes = []
    monkeypatch.setattr(lp, "_post_json", _scripted([
        (None, {"device_id": 9, "pair_code": "123456", "expires_in": 900}),
        (None, {"status": "pending"}),
        (None, {"status": "bound", "agent_id": 9, "agent_secret": "sec-9",
                "machine_name": "机"}),
    ]))
    identity = _run(lp.pair_device("ws://127.0.0.1:8000", machine_name="机",
                                   on_code=lambda c, e, d: codes.append(c)))
    assert codes == ["123456"]
    assert identity["agent_id"] == "9"
    assert identity["agent_secret"] == "sec-9"
    assert identity["server_url"] == "ws://127.0.0.1:8000"


def test_pair_expired_rotates_code(monkeypatch):
    codes = []
    monkeypatch.setattr(lp, "_post_json", _scripted([
        (None, {"device_id": 9, "pair_code": "111111", "expires_in": 900}),
        (None, {"status": "expired"}),
        (None, {"device_id": 9, "pair_code": "222222", "expires_in": 900}),
        (None, {"status": "bound", "agent_id": 9, "agent_secret": "s2",
                "machine_name": "机"}),
    ]))
    identity = _run(lp.pair_device("wss://cjyuanai.cn", machine_name="机",
                                   on_code=lambda c, e, d: codes.append(c)))
    assert codes == ["111111", "222222"]
    assert identity["agent_secret"] == "s2"


def test_pair_network_error_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr(lp, "_post_json", _scripted([
        (OSError("网络不通"), None),
        (OSError("网络不通"), None),
        (None, {"device_id": 5, "pair_code": "654321", "expires_in": 900}),
        (None, {"status": "bound", "agent_id": 5, "agent_secret": "s5",
                "machine_name": "机"}),
    ]))
    identity = _run(lp.pair_device("wss://cjyuanai.cn", machine_name="机"))
    assert identity["agent_id"] == "5"


def test_pair_locked_reinits(monkeypatch):
    """错 5 次被锁（locked）→ 重新 init 换新码继续"""
    monkeypatch.setattr(lp, "_post_json", _scripted([
        (None, {"device_id": 7, "pair_code": "333333", "expires_in": 900}),
        (None, {"status": "locked"}),
        (None, {"device_id": 7, "pair_code": "444444", "expires_in": 900}),
        (None, {"status": "pending"}),
        (None, {"status": "bound", "agent_id": 7, "agent_secret": "s7",
                "machine_name": "机"}),
    ]))
    identity = _run(lp.pair_device("wss://cjyuanai.cn", machine_name="机"))
    assert identity["agent_id"] == "7"


def test_pair_timeout_returns_none(monkeypatch):
    monkeypatch.setattr(lp, "_post_json", _scripted([
        (None, {"device_id": 7, "pair_code": "555555", "expires_in": 900}),
    ] + [(None, {"status": "pending"})] * 20))
    # total_timeout=0 → 立即超时退出（不等 30 分钟）
    identity = _run(lp.pair_device("wss://cjyuanai.cn", machine_name="机",
                                   total_timeout=0))
    assert identity is None
