# -*- coding: utf-8 -*-
"""对话沉淀候选区数据层测试（0038，T6-P1 骨架，2026-11-20）：
增查/状态机（pending→accepted/rejected）/归属校验/过期归档。"""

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
    from db.session import User, CandidateNote
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(username=name).first()
        if u:
            sess.query(CandidateNote).filter_by(user_id=u.id).delete()
            sess.delete(u)
            sess.commit()
    finally:
        sess.close()


def test_candidate_crud_and_state_machine(db):
    """增 → pending 列表 → accept 回填产物 → reject 另一条 → 归属校验"""
    name = "__cand_flow__"
    r = _mk_user(db, name)
    try:
        uid = r["id"]
        cid1 = db.add_candidate_note(uid, "sid-1", "候选A", "摘要A",
                                     '[]', "星球X", "")
        cid2 = db.add_candidate_note(uid, "sid-2", "候选B", "摘要B")
        assert cid1 and cid2

        rows = db.list_candidate_notes(uid)
        assert len(rows) == 2 and rows[0]["title"] == "候选B"  # 新→旧
        assert rows[0]["status"] == "pending"

        # accept（T23-P1 状态机：claim 占位 → finish 回填）
        assert db.claim_candidate_note(uid, cid1) is True
        assert db.finish_candidate_note(uid, cid1, planet_id=7, note_id=9) is True
        accepted_rows = db.list_candidate_notes(uid, status="accepted")
        assert len(accepted_rows) == 1 and accepted_rows[0]["id"] == cid1
        # 已接受的不可重复 claim（占位只认 pending）
        assert db.claim_candidate_note(uid, cid1) is False

        # reject：pending → rejected（保留可见）
        assert db.reject_candidate_note(uid, cid2) is True
        assert db.list_candidate_notes(uid) == []  # pending 列表空了
        rows = db.list_candidate_notes(uid, status="rejected")
        assert len(rows) == 1 and rows[0]["id"] == cid2

        # 归属校验：他人 user_id 操作 → False
        other = _mk_user(db, "__cand_other__")
        try:
            assert db.claim_candidate_note(other["id"], cid1) is False
            assert db.reject_candidate_note(other["id"], cid2) is False
        finally:
            _cleanup(db, "__cand_other__")
    finally:
        _cleanup(db, name)


def test_archive_expired_candidates(db):
    """过期归档：pending 超 30 天 → archived（只归档不删除）"""
    name = "__cand_arch__"
    r = _mk_user(db, name)
    try:
        uid = r["id"]
        cid = db.add_candidate_note(uid, "sid-x", "老候选", "摘要")
        assert cid
        from db.session import CandidateNote
        from sqlalchemy import text
        sess = db.Session()
        try:
            c = sess.query(CandidateNote).filter_by(id=cid).first()
            c.create_time = text("DATE_SUB(CURDATE(), INTERVAL 31 DAY)")
            sess.commit()
        finally:
            sess.close()
        assert db.archive_expired_candidates(days=30) >= 1
        assert db.list_candidate_notes(uid) == []  # pending 列表空
        assert len(db.list_candidate_notes(uid, status="archived")) == 1  # 归档可见
    finally:
        _cleanup(db, name)
