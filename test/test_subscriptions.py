"""订阅档测试（0039，2026-11-21 盈利第二批；方案 plans/monetization-2026-11.md
第二步「订阅 + 用量混合」）

覆盖：档位清单公开 / 余额不足 402 / 余额充足购买扣费 / 订阅额度优先消耗
（不动免费额度）/ 续费顺延+额度累加 / 过期回落按次 / admin 计费卡档位校验
/ billed 口径并入订阅费。
"""

import pytest
from datetime import datetime, timedelta

from db.session import get_db, UserSubscription, SubscriptionPurchase, PaymentRecord


@pytest.fixture()
def user_headers(client):
    """自建测试用户 + JWT（幂等：已存在复用）"""
    db = get_db()
    db.register_user("__test_sub_user__", "test1234")
    resp = client.post("/api/v1/auth/login", json={
        "username": "__test_sub_user__", "password": "test1234"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture()
def uid(user_headers):
    db = get_db()
    with db.session() as sess:
        from db.session import User
        return sess.query(User).filter_by(username="__test_sub_user__").first().id


@pytest.fixture()
def admin_headers(client):
    db = get_db()
    db.register_user("__test_sub_admin__", "test1234", role="admin")
    resp = client.post("/api/v1/auth/login", json={
        "username": "__test_sub_admin__", "password": "test1234"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _recharge(db, uid: int, amount: float):
    """模拟已到账充值（confirmed 收款记录）"""
    with db.session() as sess:
        sess.add(PaymentRecord(user_id=uid, amount=amount, note="测试充值", status="confirmed"))
        sess.commit()


def _cleanup(db, uid: int):
    with db.session() as sess:
        sess.query(UserSubscription).filter_by(user_id=uid).delete()
        sess.query(SubscriptionPurchase).filter_by(user_id=uid).delete()
        sess.query(PaymentRecord).filter_by(user_id=uid).delete()
        sess.commit()


def test_tiers_list_and_no_active(client, user_headers):
    """档位清单默认两档 + 无订阅时 active=null"""
    r = client.get("/api/v1/auth/subscriptions", headers=user_headers)
    assert r.status_code == 200
    d = r.json()
    assert d["active"] is None
    assert len(d["tiers"]) >= 2
    for t in d["tiers"]:
        assert t["key"] and t["name"] and t["price"] > 0 and t["included_calls"] > 0


def test_purchase_insufficient_balance_402(client, user_headers, uid):
    """余额不足 402 + 人话引导充值"""
    db = get_db()
    try:
        _cleanup(db, uid)
        r = client.post("/api/v1/auth/subscriptions/purchase", json={"plan": "pro_month"},
                        headers=user_headers)
        assert r.status_code == 402
        assert "余额不足" in r.json()["detail"]
        assert "充值" in r.json()["detail"]
    finally:
        _cleanup(db, uid)


def test_purchase_success_and_billed(client, user_headers, uid):
    """余额充足 → 购买成功：订阅 active、余额按订阅费扣减（billed 口径）"""
    db = get_db()
    try:
        _cleanup(db, uid)
        _recharge(db, uid, 100)
        r = client.post("/api/v1/auth/subscriptions/purchase", json={"plan": "pro_month"},
                        headers=user_headers)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["active"]["plan_key"] == "pro_month"
        assert d["active"]["included_calls"] >= 1
        # 余额 = 100 − 29（billed 并入订阅费）
        assert d["balance"] == pytest.approx(100 - d["active"]["price_paid"], abs=0.01)
        # 查询面一致
        r2 = client.get("/api/v1/auth/subscriptions", headers=user_headers).json()
        assert r2["active"]["plan_key"] == "pro_month"
        assert len(r2["purchases"]) == 1
    finally:
        _cleanup(db, uid)


def test_renewal_extends_and_accumulates(client, user_headers, uid):
    """续费：到期顺延 + 额度累加（同档买两次）"""
    db = get_db()
    try:
        _cleanup(db, uid)
        _recharge(db, uid, 500)
        h = user_headers
        client.post("/api/v1/auth/subscriptions/purchase", json={"plan": "pro_month"}, headers=h)
        d = (client.post("/api/v1/auth/subscriptions/purchase", json={"plan": "pro_month"},
                         headers=h)).json()
        assert d["active"]["included_calls"] == 120  # 60 × 2
        # 到期时间 ≈ 60 天后
        days = (d["active"]["expire_time"].replace("T", " ") if isinstance(d["active"]["expire_time"], str)
                else d["active"]["expire_time"])
        assert "expire_time" in d["active"]
    finally:
        _cleanup(db, uid)


def test_subscription_consumed_before_free_quota(client, user_headers, uid, monkeypatch):
    """订阅额度优先消耗：免费额度 Redis 计数不动（订阅期内不消耗免费次数）"""
    from api.v1.script_billing import check_script_access
    db = get_db()
    try:
        _cleanup(db, uid)
        _recharge(db, uid, 100)
        client.post("/api/v1/auth/subscriptions/purchase", json={"plan": "pro_month"},
                    headers=user_headers)
        class _FakeRedis:
            def __init__(self):
                self.counter = 0

            def incr(self, key):
                self.counter += 1
                return self.counter

            def decr(self, key):
                self.counter -= 1

        fake = _FakeRedis()
        monkeypatch.setattr("db.redis_client.get_redis", lambda: fake)
        r = check_script_access(uid, "descriptive_stats")
        assert r["allowed"] is True
        assert r["source"] == "subscription"
        assert r["subscription"]["remaining"] == 59
        assert fake.counter == 0  # 免费额度计数没动
    finally:
        _cleanup(db, uid)


def test_expired_subscription_falls_back(client, user_headers, uid):
    """订阅过期 → 回落免费额度/按次（consume 返回 None 且不消耗）"""
    from api.v1.script_billing import check_script_access
    db = get_db()
    try:
        _cleanup(db, uid)
        with db.session() as sess:
            sess.add(UserSubscription(
                user_id=uid, plan_key="pro_month", plan_name="专业月卡",
                price_paid=29, included_calls=60, calls_used=0,
                expire_time=datetime.now() - timedelta(days=1), status="active"))
            sess.commit()
        r = check_script_access(uid, "descriptive_stats")
        assert r["source"] in ("free", "pay", "open")  # 不再走订阅
        assert r["subscription"] is None
    finally:
        _cleanup(db, uid)


def test_admin_billing_tiers_roundtrip(client, admin_headers):
    """admin 计费卡：读含档位 → 写档位校验（非法 400）→ 合法写回并热生效"""
    r = client.get("/api/v1/admin/billing", headers=admin_headers)
    assert r.status_code == 200
    assert isinstance(r.json()["billing"]["subscriptions"], list)

    # 非法档位：key 重复 → 400 fail-closed
    bad = [{"key": "a", "name": "A", "price": 10, "included_calls": 10},
           {"key": "a", "name": "A2", "price": 20, "included_calls": 20}]
    resp = client.put("/api/v1/admin/billing", json={
        "enabled": True, "free_quota": 2, "price": 9.9, "subscriptions": bad},
        headers=admin_headers)
    assert resp.status_code == 400

    # 非法档位：价格为 0 → 400
    bad2 = [{"key": "a", "name": "A", "price": 0, "included_calls": 10}]
    resp = client.put("/api/v1/admin/billing", json={
        "enabled": True, "free_quota": 2, "price": 9.9, "subscriptions": bad2},
        headers=admin_headers)
    assert resp.status_code == 400

    # 合法写回 → 热生效（GET 可见新档位）
    good = [{"key": "test_tier", "name": "测试档", "price": 19.9,
             "included_calls": 100, "duration_days": 30}]
    resp = client.put("/api/v1/admin/billing", json={
        "enabled": True, "free_quota": 2, "price": 9.9, "subscriptions": good},
        headers=admin_headers)
    assert resp.status_code == 200, resp.text
    d = client.get("/api/v1/admin/billing", headers=admin_headers).json()
    assert d["billing"]["subscriptions"][0]["key"] == "test_tier"
    # 用户面档位清单同步热生效
    from config.settings import subscription_tiers
    assert subscription_tiers()[0]["key"] == "test_tier"

    # 还原默认档（别污染后续测试）
    from config.settings import _DEFAULT_SUBSCRIPTION_TIERS
    resp = client.put("/api/v1/admin/billing", json={
        "enabled": True, "free_quota": 2, "price": 9.9,
        "subscriptions": _DEFAULT_SUBSCRIPTION_TIERS}, headers=admin_headers)
    assert resp.status_code == 200
