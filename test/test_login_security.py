# -*- coding: utf-8 -*-
"""登录安全与审计测试（0036，2026-11-19 用户「登录被冻结」排查驱动）

覆盖：失败计数窗口化（15 分钟外旧失败重新起算）、锁后计数清零（防「每次
失败再锁 15 分钟」近似永久锁 DoS）、锁定期间 429 + 审计、过期锁惰性清理、
成功重置、login_attempts 审计行（fail/locked/success/frozen）。
"""

import pytest
from datetime import datetime, timedelta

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
    from db.session import User, LoginAttempt
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(username=name).first()
        if u:
            sess.query(LoginAttempt).filter_by(username=name).delete()
            sess.delete(u)
            sess.commit()
    finally:
        sess.close()


def _get_user(db, name):
    from db.session import User
    sess = db.Session()
    try:
        return sess.query(User).filter_by(username=name).first()
    finally:
        sess.close()


# ---------- 计数窗口化（db 层） ----------

def test_five_failures_in_window_lock_and_reset_counter(db):
    """窗口内 5 次失败 → 锁定 15 分钟 + 计数清零（锁后全新窗口）"""
    name = "__lock_win__"
    _mk_user(db, name)
    try:
        for _ in range(5):
            db.record_failed_login(name)
        u = _get_user(db, name)
        assert u.locked_until and u.locked_until > datetime.utcnow()
        assert u.failed_login_attempts == 0  # 锁后清零：过期后需全新 5 次
    finally:
        _cleanup(db, name)


def test_failures_outside_window_restart_count(db):
    """距上次失败超 15 分钟 → 旧计数作废重新起算（真「连续」语义，
    根治「几天前失误累计触发锁定」）"""
    name = "__lock_stale__"
    _mk_user(db, name)
    try:
        db.record_failed_login(name)
        db.record_failed_login(name)
        # 把上次失败时间拨回 20 分钟前
        from db.session import User
        sess = db.Session()
        try:
            u = sess.query(User).filter_by(username=name).first()
            u.failed_login_at = datetime.utcnow() - timedelta(minutes=20)
            sess.commit()
        finally:
            sess.close()
        db.record_failed_login(name)
        u = _get_user(db, name)
        assert u.failed_login_attempts == 1  # 窗口外旧失败作废
        assert not (u.locked_until and u.locked_until > datetime.utcnow())
    finally:
        _cleanup(db, name)


def test_expired_lock_lazy_cleared_on_login(db):
    """锁已过期 → 登录直接放行（惰性清理），不再误拦"""
    name = "__lock_expired__"
    _mk_user(db, name)
    try:
        from db.session import User
        sess = db.Session()
        try:
            u = sess.query(User).filter_by(username=name).first()
            u.locked_until = datetime.utcnow() - timedelta(minutes=1)
            u.failed_login_attempts = 5
            sess.commit()
        finally:
            sess.close()
        r = db.authenticate_user(name, "test1234")
        assert r is not None  # 过期锁不拦正确密码
    finally:
        _cleanup(db, name)


# ---------- 审计落库（login_attempts） ----------

def _attempts(db, name, result=None):
    from db.session import LoginAttempt
    sess = db.Session()
    try:
        q = sess.query(LoginAttempt).filter_by(username=name)
        if result:
            q = q.filter_by(result=result)
        return q.all()
    finally:
        sess.close()


def test_failed_login_audited(db):
    name = "__audit_fail__"
    _mk_user(db, name)
    try:
        db.log_login_attempt(name, "1.2.3.4", "test-ua", "fail", "用户名或密码错误（1/5）")
        rows = _attempts(db, name, "fail")
        assert len(rows) == 1
        assert rows[0].ip == "1.2.3.4" and rows[0].reason.startswith("用户名或密码错误")
    finally:
        _cleanup(db, name)


def test_login_http_locked_429_and_audited(client, db):
    """锁定期间登录 → 429 + 审计行 result=locked"""
    name = "__audit_locked__"
    _mk_user(db, name)
    try:
        for _ in range(5):
            db.record_failed_login(name)
        resp = client.post("/api/v1/auth/login", json={
            "username": name, "password": "whatever1"})
        assert resp.status_code == 429
        assert "临时锁定" in resp.json()["detail"]
        assert _attempts(db, name, "locked")
    finally:
        _cleanup(db, name)


def test_login_http_success_resets_and_audited(client, db):
    name = "__audit_ok__"
    _mk_user(db, name)
    try:
        db.record_failed_login(name)  # 一次旧失败
        resp = client.post("/api/v1/auth/login", json={
            "username": name, "password": "test1234"})
        assert resp.status_code == 200
        u = _get_user(db, name)
        assert u.failed_login_attempts == 0 and u.locked_until is None
        assert _attempts(db, name, "success")
    finally:
        _cleanup(db, name)


def test_login_http_frozen_403_and_audited(client, db):
    name = "__audit_frozen__"
    _mk_user(db, name)
    try:
        from db.session import User
        sess = db.Session()
        try:
            u = sess.query(User).filter_by(username=name).first()
            u.frozen_until = datetime.utcnow() + timedelta(days=3)
            u.freeze_reason = "测试冻结"
            sess.commit()
        finally:
            sess.close()
        resp = client.post("/api/v1/auth/login", json={
            "username": name, "password": "test1234"})
        assert resp.status_code == 403
        assert "冻结" in resp.json()["detail"]
        assert _attempts(db, name, "frozen")
    finally:
        _cleanup(db, name)
