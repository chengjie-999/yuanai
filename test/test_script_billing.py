# -*- coding: utf-8 -*-
"""分析技能包计费测试（0037，2026-11-19 盈利第一批）：
免费额度消耗 / 付费扣费 / 余额不足拒绝 / 关闭开关 / 成本并入 /
热配置端点。需要 MySQL + Redis（不可用则跳过）。"""

import secrets

import pytest

from db.session import get_db


def _db_or_skip():
    try:
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


def _mk_user(db, name):
    from db.session import User
    sess = db.Session()
    try:
        old = sess.query(User).filter_by(username=name).first()
        if old:
            sess.delete(old)
            sess.commit()
    finally:
        sess.close()
    r = db.register_user(name, "test1234")
    assert "error" not in r, r
    return r


def _cleanup(db, name):
    from db.session import User, ScriptCall
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(username=name).first()
        if u:
            sess.query(ScriptCall).filter_by(user_id=u.id).delete()
            sess.delete(u)
            sess.commit()
    finally:
        sess.close()


def _reset_free(uid):
    try:
        from db.redis_client import get_redis
        get_redis().delete(f"script_free:{uid}")
    except Exception:
        pass


def _script_rows(db, uid):
    from db.session import ScriptCall
    sess = db.Session()
    try:
        return sess.query(ScriptCall).filter_by(user_id=uid).all()
    finally:
        sess.close()


def test_free_quota_then_charge_then_deny(db):
    """免费 2 次（记账 0）→ 余额足扣费（记账单价）→ 余额不足拒绝"""
    from api.v1.script_billing import check_script_access
    name = "__bill_flow__"
    r = _mk_user(db, name)
    try:
        uid = r["id"]
        _reset_free(uid)
        # 免费两次
        for i in (1, 2):
            res = check_script_access(uid, "script_rfm_cluster")
            assert res["allowed"] is True
            assert res["free_used"] == i
        assert [float(x.price) for x in _script_rows(db, uid)] == [0.0, 0.0]
        # 第三次：余额 0 → 拒绝
        res = check_script_access(uid, "script_rfm_cluster")
        assert res["allowed"] is False
        assert res["reason"] == "insufficient"
        assert res["balance"] == 0.0
        assert len(_script_rows(db, uid)) == 2  # 拒绝不记账
        # 充值后（paid 造数）→ 扣费放行
        _paid_add(db, uid, 9.9)
        res = check_script_access(uid, "script_rfm_cluster")
        assert res["allowed"] is True
        rows = _script_rows(db, uid)
        assert len(rows) == 3 and float(rows[-1].price) == 9.9
    finally:
        _cleanup(db, name)


def _paid_add(db, uid, amount):
    """模拟已确认充值（payments 表确认记录）——user_paid_totals 数据源"""
    from db.session import PaymentRecord
    sess = db.Session()
    try:
        sess.add(PaymentRecord(user_id=uid, amount=amount, status="confirmed"))
        sess.commit()
    finally:
        sess.close()


def test_billing_disabled_allows(db, monkeypatch):
    from api.v1.script_billing import check_script_access
    name = "__bill_off__"
    r = _mk_user(db, name)
    try:
        uid = r["id"]
        _reset_free(uid)
        monkeypatch.setitem(__import__("config.settings", fromlist=["SCRIPT_BILLING"]).SCRIPT_BILLING,
                            "enabled", False)
        for _ in range(3):
            res = check_script_access(uid, "script_rfm_cluster")
            assert res["allowed"] is True
        assert len(_script_rows(db, uid)) == 0  # 关闭时不计账
    finally:
        _cleanup(db, name)


def test_script_calls_included_in_user_cost(db):
    """query_user_cost 的 billed 口径并入脚本售价"""
    from api.v1.script_billing import check_script_access
    name = "__bill_cost__"
    r = _mk_user(db, name)
    try:
        uid = r["id"]
        _reset_free(uid)
        check_script_access(uid, "script_a")  # 免费
        check_script_access(uid, "script_b")  # 免费
        _paid_add(db, uid, 100.0)
        check_script_access(uid, "script_a")  # 付费 9.9
        cost = db.query_user_cost(uid)
        assert abs(cost["billed_total"] - 9.9) < 0.01
        assert cost["total_calls"] == 3
    finally:
        _cleanup(db, name)


# ---------- 端点测试（设备凭据） ----------

@pytest.fixture()
def authed_dev(client, db, monkeypatch):
    """注册测试设备 + mock 设备凭据校验"""
    from api.v1.agent import router as ar
    monkeypatch.setattr(ar, "_verify_agent_secret", lambda aid, secret: True)
    from db.session import AgentDevice
    code = "YUAN-" + "-".join(secrets.token_hex(2).upper() for _ in range(3))
    with db.session() as sess:
        dev = AgentDevice(install_code=code, agent_secret="SECRET", machine_name="t")
        sess.add(dev)
        sess.commit()
        yield dev.id
        sess.delete(dev)
        sess.commit()


def test_agent_script_check_endpoint(client, db, authed_dev):
    from db.session import User
    r = db.register_user("__bill_ep__", "test1234")
    uid = r["id"]
    try:
        from db.session import AgentDevice
        with db.session() as sess:
            dev = sess.query(AgentDevice).filter_by(id=authed_dev).first()
            dev.user_id = uid
            sess.commit()
        _reset_free(uid)
        h = {"X-Agent-Id": str(authed_dev), "X-Agent-Secret": "SECRET"}
        resp = client.get("/api/v1/agent/billing/script-check?script=script_x", headers=h)
        assert resp.status_code == 200
        d = resp.json()
        assert d["allowed"] is True and d["free_used"] == 1
        # 无凭据 401/403（设备凭据鉴权拒绝）
        assert client.get("/api/v1/agent/billing/script-check").status_code in (401, 403)
    finally:
        from db.session import User as U, ScriptCall
        with db.session() as sess:
            u = sess.query(U).filter_by(id=uid).first()
            if u:
                sess.query(ScriptCall).filter_by(user_id=uid).delete()
                sess.delete(u)
                sess.commit()


@pytest.fixture(scope="module")
def admin_jwt(db):
    """本地 admin 账号 JWT（存在则直接用；否则临时注册 admin 角色账号）"""
    from api.v1.auth.utils import create_token
    admin = db.get_user_by_username("admin")
    if not admin:
        r = db.register_user("__bill_admin__", "test1234")
        from db.session import User
        with db.session() as sess:
            u = sess.query(User).filter_by(id=r["id"]).first()
            u.role = "admin"
            sess.commit()
        admin = db.get_user_by_username("__bill_admin__")
    return {"Authorization": f"Bearer {create_token(admin.id, 'admin', admin.username)}"}


def test_admin_billing_endpoints(client, db, admin_jwt):
    """GET/PUT /admin/billing 热配置（非法值 400）"""
    from config.settings import reload_script_billing, SCRIPT_BILLING
    orig = dict(SCRIPT_BILLING)
    try:
        resp = client.get("/api/v1/admin/billing", headers=admin_jwt)
        assert resp.status_code == 200
        assert "billing" in resp.json()
        resp = client.put("/api/v1/admin/billing", headers=admin_jwt,
                          json={"enabled": False, "free_quota": 0, "price": 9.9})
        assert resp.status_code == 200
        assert SCRIPT_BILLING.get("enabled") is False
        assert client.put("/api/v1/admin/billing", headers=admin_jwt,
                          json={"enabled": True, "free_quota": -1, "price": 9.9}).status_code == 400
        assert client.put("/api/v1/admin/billing", headers=admin_jwt,
                          json={"enabled": True, "free_quota": 2, "price": 99999}).status_code == 400
    finally:
        # 还原（写回 models.json + 热更新）
        from api.v1.admin.resources import _read_models_file, _write_models_file
        data = _read_models_file()
        data["_billing"] = orig
        _write_models_file(data)
        reload_script_billing()
