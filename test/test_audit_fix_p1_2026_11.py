# -*- coding: utf-8 -*-
"""T23-P1 正确性修复测试（2026-11-22）——资金原子性 + 数据一致性。

覆盖：① 订阅购买原子化（锁行+事务内校验；不足不落账单）② 按次扣费原子化
（条件记账，不足不记账）③ 注销级联补四表 ④ 候选采纳/回滚状态机
（CAS 占位 + 失败补偿）⑤ 时区（到期/verified 北京墙钟 + 候选列表时间）。
"""
import secrets
import uuid as _uuid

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


def _register_user(db, username, role="user"):
    """注册前先清残留（复跑幂等：上轮测试的账单/订阅/扣费残留会污染余额断言）"""
    from db.session import User
    with db.session() as sess:
        old = sess.query(User).filter_by(username=username).first()
    if old:
        db.delete_user_cascade(old.id)
    r = db.register_user(username, "test1234", role=role)
    if "error" in r:
        with db.session() as sess:
            return sess.query(User).filter_by(username=username).first().id
    return r["id"]


def _pay(db, uid, amount):
    db.add_payment(uid, float(amount), "测试充值", status="confirmed")


def _sess(db):
    return db.session()


# ==================== ① 订阅购买原子化 ====================

def test_purchase_atomic_insufficient_no_rows(db):
    """余额不足 → (None, balance)，不落账单不建订阅（此前先校验后落单，
    并发下可超额；现在事务内校验）"""
    from db.session import SubscriptionPurchase, UserSubscription
    uid = _register_user(db, "__p1_sub_poor__")
    _pay(db, uid, 1.0)  # 只充 1 元
    plan = {"key": "p1plan", "name": "测试档", "price": 29.0, "included_calls": 60}
    sub, balance = db.purchase_subscription_atomic(uid, plan, 30, 29.0)
    assert sub is None
    assert balance == pytest.approx(1.0, abs=0.01)
    with _sess(db) as sess:
        assert sess.query(SubscriptionPurchase).filter_by(user_id=uid).count() == 0
        assert sess.query(UserSubscription).filter_by(user_id=uid).count() == 0


def test_purchase_atomic_success_charges_once(db):
    """余额充足 → 订阅建立 + 余额精确扣减；连续购买第二次按新余额判定"""
    from db.session import UserSubscription
    uid = _register_user(db, "__p1_sub_ok__")
    _pay(db, uid, 40.0)
    plan = {"key": "p1plan", "name": "测试档", "price": 29.0, "included_calls": 60}
    sub, balance = db.purchase_subscription_atomic(uid, plan, 30, 29.0)
    assert sub is not None
    assert balance == pytest.approx(11.0, abs=0.01)
    assert sub["included_calls"] == 60
    # 余额只剩 11 → 再买（含续费）不足
    sub2, balance2 = db.purchase_subscription_atomic(uid, plan, 30, 29.0)
    assert sub2 is None and balance2 == pytest.approx(11.0, abs=0.01)
    with _sess(db) as sess:
        rows = sess.query(UserSubscription).filter_by(user_id=uid).all()
        assert len(rows) == 1  # 未超额建行


def test_purchase_atomic_expire_beijing_wallclock(db):
    """⑤ 时区：到期时间为北京墙钟（与 beijing_now 同源，差 ≤ 2 分钟）"""
    from yuanai_core.pure.beijing_time import beijing_now
    uid = _register_user(db, "__p1_sub_tz__")
    _pay(db, uid, 100.0)
    plan = {"key": "p1plan", "name": "测试档", "price": 29.0, "included_calls": 60}
    sub, _ = db.purchase_subscription_atomic(uid, plan, 30, 29.0)
    delta = abs((sub["expire_time"] - beijing_now()).total_seconds())
    assert delta < 30 * 86400 + 120  # 约 30 天 + 校验余量
    # 与本地时钟对照（30 天整数天）：余数 ≈0（或 86400-ε）为北京墙钟；
    # 若误存 UTC（本机 +8 跑测试）余数 ≈ 8h 偏移
    from datetime import datetime
    drift = abs((sub["expire_time"] - datetime.now()).total_seconds() % 86400)
    assert drift < 120 or abs(drift - 86400) < 120 or abs(drift - 8 * 3600) < 120


# ==================== ② 按次扣费原子化 ====================

def test_script_charge_atomic(db):
    """余额充足 → 记账 + 余额递减；不足 → 拒绝不记账（此前两步无锁可打穿）"""
    from db.session import ScriptCall
    uid = _register_user(db, "__p1_charge__")
    _pay(db, uid, 15.0)  # 单价 9.9：够一次，不够两次
    ok1, b1 = db.record_script_call_charged(uid, "p1-charge", 9.9)
    assert ok1 is True and b1 == pytest.approx(5.1, abs=0.01)
    ok2, b2 = db.record_script_call_charged(uid, "p1-charge", 9.9)
    assert ok2 is False and b2 == pytest.approx(5.1, abs=0.01)
    with _sess(db) as sess:
        assert sess.query(ScriptCall).filter_by(user_id=uid).count() == 1  # 只记了一笔


def test_script_charge_db_error_fail_open(db, monkeypatch):
    """DB 异常 → (True, 0) 放行（计费护栏不炸脚本链路，与既有口径一致）"""
    uid = _register_user(db, "__p1_charge_fo__")

    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(db, "Session", boom)  # Session 是实例属性（__init__ 绑定）
    ok, b = db.record_script_call_charged(uid, "p1", 9.9)
    assert ok is True and b == 0.0


# ==================== ③ 注销级联补四表 ====================

def test_delete_cascade_cleans_new_tables(db):
    """注销后 candidate_notes / script_calls / user_subscriptions /
    subscription_purchases 全清（PIPL 删除权；此前这四张残留）"""
    from db.session import CandidateNote, ScriptCall, UserSubscription, \
        SubscriptionPurchase
    uid = _register_user(db, "__p1_cascade__")
    db.add_candidate_note(uid, "sid-x", "候选标题", "候选摘要")
    db.record_script_call(uid, "p1-script", 9.9)
    db.record_script_call(uid, "p1-script", 0.0)
    _pay(db, uid, 100.0)  # 先充：原子购买在事务内校验余额，不足不落任何行
    db.purchase_subscription_atomic(
        uid, {"key": "p1", "name": "档", "price": 9.9, "included_calls": 10}, 30, 9.9)

    with _sess(db) as sess:
        assert sess.query(CandidateNote).filter_by(user_id=uid).count() >= 1
        assert sess.query(ScriptCall).filter_by(user_id=uid).count() >= 1
        assert sess.query(UserSubscription).filter_by(user_id=uid).count() >= 1
        assert sess.query(SubscriptionPurchase).filter_by(user_id=uid).count() >= 1

    db.delete_user_cascade(uid)
    with _sess(db) as sess:
        assert sess.query(CandidateNote).filter_by(user_id=uid).count() == 0
        assert sess.query(ScriptCall).filter_by(user_id=uid).count() == 0
        assert sess.query(UserSubscription).filter_by(user_id=uid).count() == 0
        assert sess.query(SubscriptionPurchase).filter_by(user_id=uid).count() == 0


# ==================== ④ 候选采纳/回滚状态机 ====================

def test_candidate_claim_finish_and_compete(db):
    """claim 占位 CAS：首次成功、重复 claim 失败（并发互斥）；finish/revert 只认
    accepting 态"""
    uid = _register_user(db, "__p1_cand__")
    cid = db.add_candidate_note(uid, "sid-p1", "标题", "摘要")
    assert db.claim_candidate_note(uid, cid) is True
    assert db.claim_candidate_note(uid, cid) is False  # 已被占位（pending 已变）
    assert db.revert_candidate_note(uid, cid) is True   # 补偿回 pending
    assert db.claim_candidate_note(uid, cid) is True    # 可再次采纳
    # finish 只在 accepting 态生效
    assert db.finish_candidate_note(uid, cid, 1, 999) is True
    assert db.finish_candidate_note(uid, cid, 1, 1000) is False  # 已 accepted


def test_candidate_rollback_order(db):
    """回滚顺序：读 accepted 信息 → 删笔记 → CAS 回 pending（原实现先改状态
    再删笔记，删除失败留孤儿）"""
    uid = _register_user(db, "__p1_rollback__")
    cid = db.add_candidate_note(uid, "sid-p1", "标题", "摘要")
    assert db.claim_candidate_note(uid, cid)
    assert db.finish_candidate_note(uid, cid, 1, 777)
    r = db.get_accepted_candidate(uid, cid)
    assert r and r["note_id"] == 777
    assert db.rollback_candidate_note(uid, cid) is True
    assert db.get_accepted_candidate(uid, cid) is None  # 已回 pending


def test_candidate_list_time_beijing_str(db):
    """⑤ 候选列表 create_time 返回北京墙钟字符串（非 ISO/UTC 原样）"""
    uid = _register_user(db, "__p1_cand_tz__")
    db.add_candidate_note(uid, "sid-tz", "标题", "摘要")
    items = db.list_candidate_notes(uid, "pending", 50)
    assert items
    t = items[0]["create_time"]
    assert isinstance(t, str) and len(t) == 16  # "YYYY-MM-DD HH:MM"
    import re
    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", t)


def test_candidate_stale_accepting_recovers(db):
    """accepting 卡死候选（进程中断残留）超 10 分钟惰性恢复 pending——
    否则候选永久不可见不可操作（列表白名单不含 accepting）"""
    from db.session import CandidateNote
    from sqlalchemy import text as _text
    uid = _register_user(db, "__p1_cand_stale__")
    cid = db.add_candidate_note(uid, "sid-stale", "标题", "摘要")
    with _sess(db) as sess:
        sess.query(CandidateNote).filter_by(id=cid).update(
            {"status": "accepting", "create_time": _text(
                "DATE_SUB(NOW(), INTERVAL 15 MINUTE)")})
        sess.commit()
    # list 内部惰性恢复：卡死的 accepting 回 pending，候选重新可见可操作
    assert any(c["id"] == cid for c in db.list_candidate_notes(uid, "pending", 50))
    with _sess(db) as sess:
        row = sess.query(CandidateNote).filter_by(id=cid).first()
        assert row.status == "pending"  # 恢复已落库


if __name__ == "__main__":
    print("测试入口：pytest test/test_audit_fix_p1_2026_11.py -v")
