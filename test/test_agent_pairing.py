# -*- coding: utf-8 -*-
"""T61-C3 设备码配对测试（2026-12-10）：init 建行/同机名复用轮换码 /
poll 五态（pending/bound/expired/locked/invalid）/错 5 次锁码 / confirm 绑定
+统一文案+设备数上限 / unbind 作废 / devices 清单。DB 层打真实本地 MySQL
（agent_devices 表，只动测试行——install_code LIKE 'PAIR-%' 或测试机器名）。
"""
import re
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from api.v1.agent import pairing as pr
from api.v1.agent import router as ar


TEST_MACHINE = "测试配对机-99"


def _wipe_test_devices():
    from db.session import get_db, AgentDevice
    db = get_db()
    with db.session() as sess:
        sess.query(AgentDevice).filter(
            AgentDevice.install_code.like("PAIR-%")).delete(synchronize_session=False)
        sess.query(AgentDevice).filter(
            AgentDevice.machine_name == TEST_MACHINE).delete(synchronize_session=False)
        sess.commit()


def _dev(device_id):
    from db.session import get_db, AgentDevice
    db = get_db()
    with db.session() as sess:
        return sess.query(AgentDevice).filter_by(id=device_id).first()


def _patch_dev(device_id, **fields):
    from db.session import get_db, AgentDevice
    db = get_db()
    with db.session() as sess:
        sess.query(AgentDevice).filter_by(id=device_id).update(fields)
        sess.commit()


def _req(uid=55555):
    """独立测试用户（真实库中无设备的干净 uid，设备数上限断言不受存量干扰）"""
    return SimpleNamespace(state=SimpleNamespace(user_id=uid))


@pytest.fixture(autouse=True)
def _clean():
    _wipe_test_devices()
    yield
    _wipe_test_devices()
    ar._bind_cache.clear()


async def _init(machine=TEST_MACHINE):
    return await pr.pair_init(pr.PairInitRequest(machine_name=machine))


async def _poll(device_id, code):
    return await pr.pair_poll(pr.PairPollRequest(device_id=device_id, pair_code=code))


# ── init ─────────────────────────────────────────────────────────────────

def test_init_creates_device_with_6digit_code():
    d = asyncio_run(_init())
    assert re.fullmatch(r"\d{6}", d["pair_code"])
    assert d["expires_in"] == pr.PAIR_CODE_TTL
    dev = _dev(d["device_id"])
    assert dev.agent_secret == ""
    assert dev.machine_name == TEST_MACHINE
    assert dev.pair_expires is not None
    assert dev.pair_failed == 0


def test_init_reuses_pending_row_and_rotates_code():
    d1 = asyncio_run(_init())
    d2 = asyncio_run(_init())
    assert d2["device_id"] == d1["device_id"]     # 同机器名复用行
    assert d2["pair_code"] != d1["pair_code"]     # 码轮换


def test_init_does_not_reuse_bound_row():
    d1 = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d1["pair_code"])))
    d2 = asyncio_run(_init())
    assert d2["device_id"] != d1["device_id"]     # 已绑定行不复用


# ── poll 状态机 ──────────────────────────────────────────────────────────

def test_poll_pending_then_bound():
    d = asyncio_run(_init())
    r = asyncio_run(_poll(d["device_id"], d["pair_code"]))
    assert r["status"] == "pending"
    assert r["expires_in"] > 0
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    r = asyncio_run(_poll(d["device_id"], d["pair_code"]))
    assert r["status"] == "bound"
    assert r["agent_id"] == d["device_id"]
    assert len(r["agent_secret"]) == 64          # token_hex(32)


def test_poll_unknown_device_is_invalid():
    assert asyncio_run(_poll(999999, "000000"))["status"] == "invalid"


def test_poll_wrong_code_counts_and_locks_after_5():
    d = asyncio_run(_init())
    for _ in range(4):
        r = asyncio_run(_poll(d["device_id"], "000000"))
        assert r["status"] == "invalid"
    assert _dev(d["device_id"]).pair_failed == 4
    r = asyncio_run(_poll(d["device_id"], "000000"))
    assert r["status"] == "locked"
    dev = _dev(d["device_id"])
    assert dev.pair_code == ""                   # 码作废
    # 作废后即使正确码也进不了 pending（expired）
    assert asyncio_run(_poll(d["device_id"], d["pair_code"]))["status"] == "expired"


def test_poll_expired():
    d = asyncio_run(_init())
    _patch_dev(d["device_id"], pair_expires=datetime.utcnow() - timedelta(seconds=1))
    assert asyncio_run(_poll(d["device_id"], d["pair_code"]))["status"] == "expired"


def test_poll_bound_requires_code_self_proof():
    d = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    # 设备 id 可猜（小整数），无码不能冒领 secret
    assert asyncio_run(_poll(d["device_id"], "111111"))["status"] == "invalid"


def test_poll_bound_code_one_time_consumption():
    """2026-12-12 审查修复回归锁：码永久保留=泄露的 6 位码=永久设备凭据
    （poll 拿 secret → 换用户 JWT → 账号接管）——bound 后发凭据即清码，
    同一码第二次 poll 必须 invalid。"""
    d = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    r = asyncio_run(_poll(d["device_id"], d["pair_code"]))
    assert r["status"] == "bound"
    assert r["agent_secret"]
    assert _dev(d["device_id"]).pair_code == ""     # 码已消费
    r2 = asyncio_run(_poll(d["device_id"], d["pair_code"]))
    assert r2["status"] == "invalid"                # 重放旧码不再发凭据


def test_poll_bound_wrong_code_locks_after_5():
    """绑定窗口期爆破防护：bound 后码未消费时错码计数，满 5 次作废。"""
    d = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    for _ in range(4):
        assert asyncio_run(_poll(d["device_id"], "000000"))["status"] == "invalid"
    assert asyncio_run(_poll(d["device_id"], "000000"))["status"] == "locked"
    assert _dev(d["device_id"]).pair_code == ""
    # 已作废后正确码也拿不到凭据
    assert asyncio_run(_poll(d["device_id"], d["pair_code"]))["status"] == "invalid"


# ── confirm（网站侧）─────────────────────────────────────────────────────

def test_confirm_binds_and_consumes_code():
    d = asyncio_run(_init())
    r = asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    assert r["ok"] is True
    dev = _dev(d["device_id"])
    assert dev.user_id == 55555
    assert dev.agent_secret
    assert dev.pair_expires is None               # 已消费
    assert dev.pair_code == d["pair_code"]        # 保留供 poll 自证
    assert dev.enabled == 1


def test_confirm_invalid_or_consumed_code_unified_400():
    with pytest.raises(Exception) as ei:
        asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code="000000")))
    assert ei.value.status_code == 400
    assert "配对码无效或已过期" in ei.value.detail
    # 已消费的码再输 → 同文案
    d = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    with pytest.raises(Exception) as ei2:
        asyncio_run(pr.pair_confirm(_req(4), pr.PairConfirmRequest(code=d["pair_code"])))
    assert ei2.value.status_code == 400


def test_confirm_enforces_device_limit(monkeypatch):
    import config.settings as _s
    monkeypatch.setattr(_s, "AGENT_MAX_DEVICES_PER_USER", 1)
    d1 = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d1["pair_code"])))
    d2 = asyncio_run(_init())
    with pytest.raises(Exception) as ei:
        asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d2["pair_code"])))
    assert ei.value.status_code == 400
    assert "上限" in ei.value.detail


# ── unbind / devices ─────────────────────────────────────────────────────

def test_unbind_revokes_and_poll_turns_expired():
    d = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    r = asyncio_run(pr.pair_unbind(_req(), pr.PairUnbindRequest(device_id=d["device_id"])))
    assert r["ok"] is True
    dev = _dev(d["device_id"])
    assert dev.user_id is None and dev.agent_secret == ""
    # 本地旧身份轮询 → expired → 自动重新配对
    assert asyncio_run(_poll(d["device_id"], d["pair_code"]))["status"] == "expired"


def test_unbind_other_users_device_404():
    d = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    with pytest.raises(Exception) as ei:
        asyncio_run(pr.pair_unbind(_req(99), pr.PairUnbindRequest(device_id=d["device_id"])))
    assert ei.value.status_code == 404


def test_devices_lists_only_bound_of_uid():
    d = asyncio_run(_init())
    asyncio_run(pr.pair_confirm(_req(), pr.PairConfirmRequest(code=d["pair_code"])))
    r = asyncio_run(pr.pair_devices(_req()))
    assert [x["device_id"] for x in r["devices"]] == [d["device_id"]]
    assert r["devices"][0]["machine_name"] == TEST_MACHINE
    # 别的用户列表为空
    assert asyncio_run(pr.pair_devices(_req(99)))["devices"] == []


def test_public_paths_in_middleware():
    from api.v1.middleware import is_public
    assert is_public("/api/v1/agent/pair/init")
    assert is_public("/api/v1/agent/pair/poll")
    assert not is_public("/api/v1/agent/pair/confirm")


# ── 工具 ─────────────────────────────────────────────────────────────────

def asyncio_run(coro):
    import asyncio
    return asyncio.run(coro)
