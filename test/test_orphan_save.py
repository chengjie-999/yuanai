# -*- coding: utf-8 -*-
"""T46（2026-12-07）断连兜底落库测试：_persist_orphan_turn——用户切换页面/断连时
本轮对话不丢（生成在后台任务里跑完、done 帧未送达则由服务端整体落库）：
确定性 msg_id 幂等 / turn 全局计算 / 尾部指纹守卫 / 会话缺失静默跳过"""
import asyncio
import hashlib
import uuid

import pytest

from api.v1.models import ChatRequest


def _sid():
    return f"orphan-{uuid.uuid4().hex[:12]}"


def _cleanup(sid):
    from db.session import AIChat, AIChatFeedback, SessionMemoryState, ChatSession
    from api.v1.db_helpers import get_db
    db = get_db()
    sess = db.Session()
    try:
        sess.query(AIChat).filter_by(session_id=sid).delete()
        sess.query(AIChatFeedback).filter_by(session_id=sid).delete()
        sess.query(SessionMemoryState).filter_by(session_id=sid).delete()
        sess.query(ChatSession).filter_by(session_id=sid).delete()
        sess.commit()
    finally:
        sess.close()


def _new_session(client, h):
    """API 建会话（归属测试账号），返回 (session_id, user_id)"""
    resp = client.post("/api/v1/chat/session/new", json={"title": "断连兜底测试"}, headers=h)
    assert resp.status_code == 200, resp.text
    sid = resp.json()["session_id"]
    from api.v1.db_helpers import get_db
    from db.session import ChatSession
    db = get_db()
    sess = db.Session()
    try:
        row = sess.query(ChatSession).filter_by(session_id=sid).first()
        uid = row.user_id if row else 0
    finally:
        sess.close()
    return sid, uid


def _rows(sid):
    from api.v1.db_helpers import get_db
    from db.session import AIChat
    db = get_db()
    sess = db.Session()
    try:
        rows = sess.query(AIChat).filter_by(session_id=sid).order_by(AIChat.id).all()
        return [(r.role, r.content, r.msg_id, r.turn) for r in rows]
    finally:
        sess.close()


def _run_orphan(sid, uid, prompt, text):
    from api.v1.chat.router import _persist_orphan_turn
    asyncio.run(_persist_orphan_turn(ChatRequest(prompt=prompt, session_id=sid), uid, text))


def _expected_ids(sid, turn, prompt):
    base = hashlib.sha1(f"{sid}|{turn}|{prompt}".encode("utf-8")).hexdigest()[:16]
    return "s" + base, "a" + base


class TestOrphanTurnSave:
    def test_save_new_turn_deterministic_ids(self, client, auth_headers):
        """兜底落库：user+assistant 两行、确定性 msg_id、turn 从 1 起"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        sid, uid = _new_session(client, auth_headers)
        try:
            _run_orphan(sid, uid, "你好", "你好，我是小元")
            rows = _rows(sid)
            assert len(rows) == 2
            u, a = rows
            assert u[0] == "user" and a[0] == "assistant"
            assert u[1] == "你好" and a[1] == "你好，我是小元"
            su, sa = _expected_ids(sid, 1, "你好")
            assert u[2] == su and a[2] == sa
            assert u[3] == 1 and a[3] == 1
        finally:
            _cleanup(sid)

    def test_repeat_save_skipped_by_fingerprint(self, client, auth_headers):
        """幂等：同 prompt 重复兜底保存被尾部指纹守卫拦截，不产生重复行"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        sid, uid = _new_session(client, auth_headers)
        try:
            _run_orphan(sid, uid, "第一问", "答复一")
            _run_orphan(sid, uid, "第一问", "答复一")  # 客户端保存晚到等场景重跑
            rows = _rows(sid)
            assert len(rows) == 2
        finally:
            _cleanup(sid)

    def test_second_turn_increment(self, client, auth_headers):
        """turn 全局计算：第二轮（不同 prompt）turn=2，且再重复保存仍被守卫拦截"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        sid, uid = _new_session(client, auth_headers)
        try:
            _run_orphan(sid, uid, "第一问", "答复一")
            _run_orphan(sid, uid, "第二问", "答复二")
            rows = _rows(sid)
            assert len(rows) == 4
            assert [r[3] for r in rows] == [1, 1, 2, 2]
            u2, a2 = rows[2], rows[3]
            su, sa = _expected_ids(sid, 2, "第二问")
            assert u2[2] == su and a2[2] == sa
            _run_orphan(sid, uid, "第二问", "答复二")
            assert len(_rows(sid)) == 4
        finally:
            _cleanup(sid)

    def test_missing_session_skips_silently(self, client, auth_headers):
        """会话不存在（异常输入）→ 静默跳过，不落孤儿行、不抛异常"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        sid = f"orphan-nonexist-{uuid.uuid4().hex[:12]}"
        _run_orphan(sid, 1, "你好", "答复")
        assert _rows(sid) == []

    def test_empty_assistant_text_uses_safe_error(self, client, auth_headers):
        """生成异常兜底：assistant 文本为空时落 _SAFE_ERROR，不落空行"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        sid, uid = _new_session(client, auth_headers)
        try:
            _run_orphan(sid, uid, "问个问题", "")
            rows = _rows(sid)
            assert len(rows) == 2
            assert rows[1][0] == "assistant"
            assert rows[1][1]  # 非空兜底文案
        finally:
            _cleanup(sid)
