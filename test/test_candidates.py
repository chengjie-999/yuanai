"""对话沉淀候选区测试（T6-P1，2026-11-21；设计 plans/planet-candidates-2026-11.md）

覆盖：生成链护栏（阈值/限额/LLM 异常/JSON 容错/弱候选）+ 端点闭环
（列表过滤/采纳晋升星球笔记 source=ai/拒绝/回滚删笔记回 pending/归属 404）。
生成链单测不触发真实网络——get_llm 与 get_db 注入 fake。
"""

import json

import pytest

from db.session import get_db, CandidateNote, PlanetNote, Planet


@pytest.fixture()
def user_headers(client):
    db = get_db()
    db.register_user("__test_cand_user__", "test1234")
    resp = client.post("/api/v1/auth/login", json={
        "username": "__test_cand_user__", "password": "test1234"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture()
def uid(user_headers):
    db = get_db()
    with db.session() as sess:
        from db.session import User
        return sess.query(User).filter_by(username="__test_cand_user__").first().id


def _cleanup(uid: int):
    db = get_db()
    with db.session() as sess:
        sess.query(CandidateNote).filter_by(user_id=uid).delete()
        sess.query(PlanetNote).filter_by(user_id=uid).delete()
        sess.query(Planet).filter_by(user_id=uid).delete()
        sess.commit()


# ==================== 生成链（fake 注入，零网络） ====================

def _fake_db(messages=None, stats=None, added=None, pending=None):
    """fake get_db：worker 只依赖 get_session_stats/get_chats/add_candidate_note/
    list_candidate_notes（T32 pending 防重）"""
    return type("FakeDB", (), {
        "get_session_stats": lambda self, sid: stats or {"msg_count": 10, "total_chars": 3000},
        "get_chats": lambda self, sid: messages or [
            {"role": "user", "content": f"第{i}条消息内容" * 10, "msg_id": f"m{i}", "sender": ""}
            for i in range(8)],
        "add_candidate_note": lambda self, *a, **kw: added if added is not None else 1,
        "list_candidate_notes": lambda self, *a, **kw: pending or [],
    })()


def _fake_llm(content: str):
    class _Msg:
        def __init__(self, c):
            self.content = c
    class _LLM:
        def invoke(self, msgs):
            return _Msg(content)
    return _LLM()


def test_gen_below_threshold_skips():
    from api.v1.chat.candidate_worker import run_candidate_gen
    r = run_candidate_gen("s1", 1, msg_count=3, total_chars=100)
    assert r["skipped"] == "below_threshold"


def test_gen_daily_quota_skips(monkeypatch):
    from api.v1.chat import candidate_worker as cw
    monkeypatch.setattr("db.session.get_db", lambda: _fake_db())
    monkeypatch.setattr("api.v1.db_helpers.check_daily_quota", lambda k, limit: False)
    r = cw.run_candidate_gen("s1", 1, msg_count=10, total_chars=3000)
    assert r["skipped"] == "daily_quota_exceeded"


def test_gen_pending_unresolved_skips_before_quota(monkeypatch):
    """T32 频率整改：同会话 pending 未清 → 不再生成，且不消耗每日 quota"""
    from api.v1.chat import candidate_worker as cw
    quota_called = []
    monkeypatch.setattr("db.session.get_db",
                        lambda: _fake_db(pending=[{"id": 1, "status": "pending"}]))
    monkeypatch.setattr("api.v1.db_helpers.check_daily_quota",
                        lambda k, limit: quota_called.append(k) or True)
    r = cw.run_candidate_gen("s1", 1, msg_count=10, total_chars=3000)
    assert r["skipped"] == "pending_unresolved"
    assert quota_called == []  # 省 quota：pending 防重在每日限额之前


def test_prompt_humanized_and_diagram_aware():
    """T32 提示词：配图要求（表格/mermaid/html）+ skip 强化，不导向符号堆砌"""
    from api.v1.chat.candidate_worker import _PROMPT
    assert "mermaid" in _PROMPT and "flowchart" in _PROMPT
    assert "markdown 表格" in _PROMPT
    assert "html" in _PROMPT
    assert "宁缺毋滥" in _PROMPT  # skip 强化
    assert "不要堆砌符号" in _PROMPT


def test_gen_success_creates_candidate(monkeypatch):
    from api.v1.chat import candidate_worker as cw
    added = {}
    db = _fake_db(added=None)
    db.add_candidate_note = lambda *a, **kw: added.update(a=a, kw=kw) or 7
    monkeypatch.setattr("db.session.get_db", lambda: db)
    monkeypatch.setattr("api.v1.db_helpers.check_daily_quota", lambda k, limit: True)
    monkeypatch.setattr("yuanai_core.core.lc.get_llm", lambda *a, **kw: _fake_llm(
        json.dumps({"skip": False, "title": "测试标题", "summary": "这是候选笔记的正文内容，" * 8,
                    "suggest_planet": "数据分析", "source_refs": ["m1", "m2"]},
                   ensure_ascii=False)))
    r = cw.run_candidate_gen("s1", 1, msg_count=10, total_chars=3000)
    assert r["generated"] == 7
    # 位置参数序：user_id, session_id, title, summary；kw=source_refs/suggest_planet
    a, kw = added["a"], added["kw"]
    assert a[1] == "s1"
    assert a[2] == "测试标题"
    assert kw["suggest_planet"] == "数据分析"
    assert json.loads(kw["source_refs"]) == ["m1", "m2"]


def test_gen_llm_error_skips(monkeypatch):
    from api.v1.chat import candidate_worker as cw
    monkeypatch.setattr("db.session.get_db", lambda: _fake_db())
    monkeypatch.setattr("api.v1.db_helpers.check_daily_quota", lambda k, limit: True)

    class _Boom:
        def invoke(self, msgs):
            raise RuntimeError("boom")
    monkeypatch.setattr("yuanai_core.core.lc.get_llm", lambda *a, **kw: _Boom())
    r = cw.run_candidate_gen("s1", 1, msg_count=10, total_chars=3000)
    assert r["skipped"] == "llm_error"


def test_gen_skip_true_and_weak(monkeypatch):
    from api.v1.chat import candidate_worker as cw
    monkeypatch.setattr("db.session.get_db", lambda: _fake_db())
    monkeypatch.setattr("api.v1.db_helpers.check_daily_quota", lambda k, limit: True)
    # skip=true → no_candidate
    monkeypatch.setattr("yuanai_core.core.lc.get_llm",
                        lambda *a, **kw: _fake_llm('{"skip": true}'))
    assert cw.run_candidate_gen("s1", 1, msg_count=10, total_chars=3000)["skipped"] == "no_candidate"
    # 正文过短 → weak_candidate
    monkeypatch.setattr("yuanai_core.core.lc.get_llm",
                        lambda *a, **kw: _fake_llm('{"title": "t", "summary": "太短"}'))
    assert cw.run_candidate_gen("s1", 1, msg_count=10, total_chars=3000)["skipped"] == "weak_candidate"


# ==================== 端点闭环（真实 DB） ====================

def test_list_empty_and_filter(client, user_headers, uid):
    _cleanup(uid)
    r = client.get("/api/v1/planet/candidates", headers=user_headers)
    assert r.status_code == 200
    assert r.json()["items"] == []

    db = get_db()
    db.add_candidate_note(uid, "s-aaa", "候选A", "内容" * 30)
    db.add_candidate_note(uid, "s-bbb", "候选B", "内容" * 30)
    r = client.get("/api/v1/planet/candidates", headers=user_headers)
    assert len(r.json()["items"]) == 2
    # session 过滤
    r = client.get("/api/v1/planet/candidates?session_id=s-aaa", headers=user_headers)
    items = r.json()["items"]
    assert len(items) == 1 and items[0]["title"] == "候选A"
    # 非法 status
    assert client.get("/api/v1/planet/candidates?status=xxx", headers=user_headers).status_code == 400
    _cleanup(uid)


def test_accept_promotes_to_planet_note(client, user_headers, uid):
    _cleanup(uid)
    db = get_db()
    cid = db.add_candidate_note(uid, "s-1", "晋升测试", "这是晋升后的笔记正文。" * 10,
                                suggest_planet="测试星球")
    r = client.post(f"/api/v1/planet/candidates/{cid}/accept", headers=user_headers)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["planet_id"] > 0 and d["note_id"] > 0
    # 星球按建议名创建 + 笔记内容/来源正确（source=ai 标识）
    with db.session() as sess:
        p = sess.query(Planet).filter_by(id=d["planet_id"]).first()
        assert p.name == "测试星球"
        n = sess.query(PlanetNote).filter_by(id=d["note_id"]).first()
        assert n.source == "ai"
        assert "晋升后的笔记正文" in n.content
    # 候选状态回填
    cand = db.get_candidate_note(uid, cid)
    assert cand["status"] == "accepted"
    assert cand["accepted_note_id"] == d["note_id"]
    # 再采纳同一候选 → 400
    r = client.post(f"/api/v1/planet/candidates/{cid}/accept", headers=user_headers)
    assert r.status_code == 400
    # 不存在 → 404
    assert client.post("/api/v1/planet/candidates/999999/accept", headers=user_headers).status_code == 404
    _cleanup(uid)


def test_reject_and_resume(client, user_headers, uid):
    _cleanup(uid)
    db = get_db()
    cid = db.add_candidate_note(uid, "s-1", "拒测试", "内容" * 30)
    r = client.post(f"/api/v1/planet/candidates/{cid}/reject", headers=user_headers)
    assert r.status_code == 200
    assert db.get_candidate_note(uid, cid)["status"] == "rejected"
    # 再拒绝 → 404（状态不允许）
    assert client.post(f"/api/v1/planet/candidates/{cid}/reject", headers=user_headers).status_code == 404
    _cleanup(uid)


def test_rollback_deletes_note_and_resets(client, user_headers, uid):
    """回滚：已采纳 → 删除晋升笔记 + 候选回 pending（写回提案制的反向例外）"""
    _cleanup(uid)
    db = get_db()
    cid = db.add_candidate_note(uid, "s-1", "回滚测试", "内容" * 30, suggest_planet="收件箱")
    d = client.post(f"/api/v1/planet/candidates/{cid}/accept", headers=user_headers).json()
    nid = d["note_id"]
    assert db.get_candidate_note(uid, cid)["status"] == "accepted"

    r = client.post(f"/api/v1/planet/candidates/{cid}/rollback", headers=user_headers)
    assert r.status_code == 200, r.text
    cand = db.get_candidate_note(uid, cid)
    assert cand["status"] == "pending"
    assert cand["accepted_note_id"] is None
    with db.session() as sess:
        assert sess.query(PlanetNote).filter_by(id=nid).first() is None
    # pending 态再回滚 → 404
    assert client.post(f"/api/v1/planet/candidates/{cid}/rollback", headers=user_headers).status_code == 404
    _cleanup(uid)
