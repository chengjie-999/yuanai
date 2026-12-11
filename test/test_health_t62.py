# -*- coding: utf-8 -*-
"""T62 阶段 0 /health 扩展测试（2026-12-10）：DB 异常 degraded / 超阈值
degraded / 60s 计数缓存。零真实 DB——db.session.get_db 打桩。"""
import time

import pytest


class _Scalar:
    def __init__(self, v):
        self.v = v

    def scalar(self):
        return self.v


class _FakeSess:
    def __init__(self, err=False, counts=None):
        self.err = err
        self.counts = counts or {"chat": 10, "archive": 2, "jobs": 3}
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, t):
        self.calls.append(str(t))
        if self.err:
            raise RuntimeError("db down")
        sql = str(t)
        if "SELECT 1" in sql:
            return None
        if "FROM ai_chat_archive" in sql:
            return _Scalar(self.counts["archive"])
        if "FROM agent_jobs" in sql:
            return _Scalar(self.counts["jobs"])
        return _Scalar(self.counts["chat"])


class _FakeDB:
    def __init__(self, sess):
        self._sess = sess

    def session(self):
        return self._sess


@pytest.fixture(autouse=True)
def _reset_cache(monkeypatch):
    import api.main as m
    m._health_cache = None
    yield
    m._health_cache = None


def _install_db(monkeypatch, sess):
    import db.session as ds
    monkeypatch.setattr(ds, "get_db", lambda: _FakeDB(sess))


def _call_health():
    from api.main import health_check
    return health_check()


def test_health_ok_with_counts(monkeypatch):
    sess = _FakeSess()
    _install_db(monkeypatch, sess)
    body = _call_health()
    assert body["status"] == "healthy"
    assert body["checks"]["db"] == "ok"
    assert body["checks"]["ai_chat_rows"] == 10
    assert body["checks"]["jobs_backlog"] == 3


def test_health_db_error_degraded(monkeypatch):
    _install_db(monkeypatch, _FakeSess(err=True))
    body = _call_health()
    assert body["status"] == "degraded"
    assert body["checks"]["db"] == "error"


def test_health_threshold_degraded(monkeypatch):
    # 行数超阈值 → degraded（阈值 monkeypatch 成小值，行数打桩超它）
    import config.settings as _s
    monkeypatch.setattr(_s, "CHAT_TABLE_WARN_ROWS", 5)
    _install_db(monkeypatch, _FakeSess(counts={"chat": 100, "archive": 0, "jobs": 0}))
    assert _call_health()["status"] == "degraded"
    # 积压超阈值 → degraded
    monkeypatch.setattr(_s, "CHAT_TABLE_WARN_ROWS", 10 ** 9)
    monkeypatch.setattr(_s, "JOBS_BACKLOG_WARN", 2)
    _install_db(monkeypatch, _FakeSess(counts={"chat": 100, "archive": 0, "jobs": 9}))
    assert _call_health()["status"] == "degraded"


def test_health_counts_cached_60s(monkeypatch):
    sess = _FakeSess()
    _install_db(monkeypatch, sess)
    _call_health()
    _call_health()
    assert len(sess.calls) == 4  # 第二次命中缓存，不再查库（4=SELECT 1 + 3 计数）


def test_health_missing_table_skips_check(monkeypatch):
    """表未建（迁移前）→ 该计数 None，不把 /health 拖成 degraded"""
    class _PartialSess(_FakeSess):
        def execute(self, t):
            sql = str(t)
            if "FROM ai_chat_archive" in sql:
                raise RuntimeError("no such table")
            return super().execute(t)

    _install_db(monkeypatch, _PartialSess())
    body = _call_health()
    assert body["status"] == "healthy"
    assert body["checks"]["ai_chat_archive_rows"] is None
