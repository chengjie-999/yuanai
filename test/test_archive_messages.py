# -*- coding: utf-8 -*-
"""T62 阶段 0 消息表归档测试（2026-12-10）：冷会话选批 / 演练不动数据 /
搬冷表+删热行 / 幂等重跑 / 读路径热冷合并（含归档后复活会话）。

DB 层打真实本地 MySQL（ai_chat/ai_chat_archive/chat_session，只动
test-arch- 前缀测试会话）；get_db() 初始化时自动应用迁移 0046。"""
import sys
import os
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts import archive_messages as am  # noqa: E402
from db.session import get_db, AIChat, AIChatArchive, ChatSession  # noqa: E402

PREFIX = "test-arch-"


@pytest.fixture(autouse=True)
def _clean():
    db = get_db()
    with db.session() as sess:
        sess.query(AIChat).filter(AIChat.session_id.like(PREFIX + "%")).delete()
        sess.query(AIChatArchive).filter(
            AIChatArchive.session_id.like(PREFIX + "%")).delete()
        sess.query(ChatSession).filter(
            ChatSession.session_id.like(PREFIX + "%")).delete()
        sess.commit()
    yield
    with db.session() as sess:
        sess.query(AIChat).filter(AIChat.session_id.like(PREFIX + "%")).delete()
        sess.query(AIChatArchive).filter(
            AIChatArchive.session_id.like(PREFIX + "%")).delete()
        sess.query(ChatSession).filter(
            ChatSession.session_id.like(PREFIX + "%")).delete()
        sess.commit()


def _make_cold_session(db, sid, n=3, days_ago=400):
    """建一个 N 月无活动的冷会话（消息 create_time 同步设旧）"""
    old = datetime.utcnow() - timedelta(days=days_ago)
    with db.session() as sess:
        sess.add(ChatSession(session_id=sid, title="归档测试会话", is_main=0,
                             update_time=old))
        sess.flush()
        for i in range(n):
            sess.add(AIChat(session_id=sid, role="user" if i % 2 == 0 else "assistant",
                            content=f"消息{i}", create_time=old + timedelta(seconds=i)))
        sess.commit()


def _counts(db, sid):
    with db.session() as sess:
        hot = sess.query(AIChat).filter_by(session_id=sid).count()
        cold = sess.query(AIChatArchive).filter_by(session_id=sid).count()
    return hot, cold


def test_plan_selects_only_cold_sessions():
    db = get_db()
    _make_cold_session(db, PREFIX + "cold")
    _make_cold_session(db, PREFIX + "hot", days_ago=1)   # 1 天前活跃 → 不选
    plan = am._plan(db, months=6, limit=100)
    sids = [s for s, _ in plan if s.startswith(PREFIX)]
    assert PREFIX + "cold" in sids
    assert PREFIX + "hot" not in sids
    assert not any(s.startswith(PREFIX + "main") for s in sids)


def test_dry_run_does_not_mutate():
    db = get_db()
    _make_cold_session(db, PREFIX + "dry")
    before = _counts(db, PREFIX + "dry")
    # 缺省演练路径（直接调 main 缺 --apply 分支逻辑）
    plan = am._plan(db, months=6, limit=100)
    assert before == _counts(db, PREFIX + "dry")
    assert (PREFIX + "dry", 3) in plan


def test_move_session_archives_and_deletes_hot():
    db = get_db()
    _make_cold_session(db, PREFIX + "mv", n=5)
    moved = am._move_session(db, PREFIX + "mv")
    assert moved == 5
    hot, cold = _counts(db, PREFIX + "mv")
    assert hot == 0 and cold == 5
    # 冷表 id 保留原 id（排序稳定、防重复归档的基石）
    with db.session() as sess:
        ids = [r[0] for r in sess.query(AIChatArchive.id)
               .filter_by(session_id=PREFIX + "mv").all()]
    assert ids == sorted(ids)


def test_move_session_idempotent_rerun():
    db = get_db()
    _make_cold_session(db, PREFIX + "idem", n=4)
    am._move_session(db, PREFIX + "idem")
    am._move_session(db, PREFIX + "idem")   # 重跑：无热行 → 无操作不报错
    assert _counts(db, PREFIX + "idem") == (0, 4)


def test_get_chats_merges_archive_after_move():
    db = get_db()
    _make_cold_session(db, PREFIX + "merge", n=6)
    am._move_session(db, PREFIX + "merge")
    chats = db.get_chats(PREFIX + "merge")
    assert len(chats) == 6
    assert [c["content"] for c in chats] == [f"消息{i}" for i in range(6)]


def test_get_chats_merges_revived_session():
    """归档后继续发言（会话复活）：新消息落热表，历史从冷表合并，不丢"""
    db = get_db()
    _make_cold_session(db, PREFIX + "revive", n=3)
    am._move_session(db, PREFIX + "revive")
    with db.session() as sess:
        sess.add(AIChat(session_id=PREFIX + "revive", role="user", content="新消息"))
        sess.commit()
    chats = db.get_chats(PREFIX + "revive")
    assert [c["content"] for c in chats] == ["消息0", "消息1", "消息2", "新消息"]
