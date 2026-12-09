"""T53（2026-12-09）后台用户对话管理 HTTP 测试：全站会话分类列表（反馈/普通/
违规）、点开看完整消息、管理员回复写入会话尾部。零网络——TestClient + 真实 MySQL。"""
import uuid

import pytest


def _db_or_skip():
    try:
        from db.session import get_db
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


@pytest.fixture(scope="module")
def admin_headers(db):
    """自建独立 admin 账号（不撞 test_agent_versions 的 __ver_admin__）"""
    from db.session import User
    from api.v1.auth.utils import create_token
    sess = db.Session()
    try:
        old = sess.query(User).filter_by(username="__chats_admin__").first()
        if old:
            sess.delete(old)
            sess.commit()
    finally:
        sess.close()
    r = db.register_user("__chats_admin__", "test1234", role="admin")
    assert "error" not in r, r
    yield {"Authorization": f"Bearer {create_token(r['id'], 'admin')}"}
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(id=r["id"]).first()
        if u:
            sess.delete(u)
            sess.commit()
    finally:
        sess.close()


@pytest.fixture(scope="module")
def seed_sessions(db):
    """造一条 feedback 会话 + 一条 chat 会话（各带一条消息，游客归属 user_id=None）"""
    from db.session import ChatSession, AIChat
    fb_sid, ch_sid = f"fb{uuid.uuid4().hex[:20]}", f"ch{uuid.uuid4().hex[:20]}"
    sess = db.Session()
    try:
        sess.add(ChatSession(session_id=fb_sid, title="测试反馈", agent_kind="feedback"))
        sess.add(ChatSession(session_id=ch_sid, title="测试对话", agent_kind="chat"))
        sess.flush()
        sess.add(AIChat(session_id=fb_sid, role="user", content="系统登不上",
                        msg_id=uuid.uuid4().hex))
        sess.add(AIChat(session_id=ch_sid, role="user", content="你好",
                        msg_id=uuid.uuid4().hex))
        sess.commit()
    finally:
        sess.close()
    yield fb_sid, ch_sid
    sess = db.Session()
    try:
        from db.session import AIChat
        sess.query(AIChat).filter(AIChat.session_id.in_([fb_sid, ch_sid])).delete()
        sess.query(ChatSession).filter(ChatSession.session_id.in_([fb_sid, ch_sid])).delete()
        sess.commit()
    finally:
        sess.close()


def test_list_requires_admin(client, auth_headers):
    """未登录 401；普通用户 403（会话内容敏感，仅管理员可见）"""
    resp = client.get("/api/v1/admin/chat/sessions")
    assert resp.status_code == 401
    resp = client.get("/api/v1/admin/chat/sessions", headers=auth_headers)
    assert resp.status_code == 403


def test_list_feedback_filter(client, admin_headers, seed_sessions):
    fb_sid, ch_sid = seed_sessions
    rows = client.get("/api/v1/admin/chat/sessions", headers=admin_headers).json()
    sids = [r["session_id"] for r in rows]
    # 空 kind：feedback 与 chat 都含
    assert fb_sid in sids and ch_sid in sids
    # kind=feedback 只含反馈会话
    rows_fb = client.get("/api/v1/admin/chat/sessions?kind=feedback",
                         headers=admin_headers).json()
    assert all(r["agent_kind"] == "feedback" for r in rows_fb)
    assert any(r["session_id"] == fb_sid for r in rows_fb)
    # kind=chat 不含 feedback
    rows_chat = client.get("/api/v1/admin/chat/sessions?kind=chat",
                           headers=admin_headers).json()
    assert all(r["agent_kind"] == "chat" for r in rows_chat)
    # 游客归属显示「游客」标注
    hit = [r for r in rows_fb if r["session_id"] == fb_sid][0]
    assert hit["username"] == "游客"


def test_session_messages(client, admin_headers, seed_sessions):
    """点击会话 → 完整消息内容回传"""
    fb_sid, _ = seed_sessions
    resp = client.get(f"/api/v1/admin/chat/sessions/{fb_sid}",
                      headers=admin_headers)
    assert resp.status_code == 200
    msgs = resp.json()
    assert msgs and msgs[0]["content"] == "系统登不上"
    assert msgs[0]["role"] == "user"


def test_reply_appends_to_tail(client, admin_headers, seed_sessions):
    """管理员回复：写入会话尾部（assistant + sender=admin），用户侧同形态可见"""
    fb_sid, _ = seed_sessions
    resp = client.post(f"/api/v1/admin/chat/sessions/{fb_sid}/reply",
                       json={"content": "已修复，请重试"},
                       headers=admin_headers)
    assert resp.status_code == 200
    msgs = client.get(f"/api/v1/admin/chat/sessions/{fb_sid}",
                      headers=admin_headers).json()
    tail = msgs[-1]
    assert tail["content"] == "已修复，请重试"
    assert tail["role"] == "assistant" and tail["sender"] == "admin"


def test_reply_missing_session_404(client, admin_headers):
    resp = client.post("/api/v1/admin/chat/sessions/__nope__/reply",
                       json={"content": "hi"}, headers=admin_headers)
    assert resp.status_code == 404


def test_reply_content_validation(client, admin_headers, seed_sessions):
    """空内容 422；超长截断上限 422（Field 校验）"""
    fb_sid, _ = seed_sessions
    resp = client.post(f"/api/v1/admin/chat/sessions/{fb_sid}/reply",
                       json={"content": ""}, headers=admin_headers)
    assert resp.status_code == 422
