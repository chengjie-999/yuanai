"""笔记 AI 字段 + 复审徽章测试（知识星球 P2，2026-11-21；路线
docs/knowledge-planet-vision-2026-11.md §4）

覆盖：生成链护栏（源变 hash 检测/过短跳过/LLM 成功写入/坏 JSON）+ 端点
（verify 切换徽章 + get_note 字段回传 + 归属 404）。生成链 fake 注入零网络。
"""

import json

import pytest

from db.session import get_db, PlanetNote, Planet


@pytest.fixture()
def user_headers(client):
    db = get_db()
    db.register_user("__test_nf_user__", "test1234")
    resp = client.post("/api/v1/auth/login", json={
        "username": "__test_nf_user__", "password": "test1234"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture()
def uid(user_headers):
    db = get_db()
    with db.session() as sess:
        from db.session import User
        return sess.query(User).filter_by(username="__test_nf_user__").first().id


def _cleanup(uid: int):
    db = get_db()
    with db.session() as sess:
        sess.query(PlanetNote).filter_by(user_id=uid).delete()
        sess.query(Planet).filter_by(user_id=uid).delete()
        sess.commit()


def _note(uid: int, content: str, ai_hash: str = "") -> int:
    db = get_db()
    return db.add_note(uid, 0, 0, "测试笔记", content, source="user")


def _fake_llm(content: str):
    class _Msg:
        def __init__(self, c):
            self.content = c
    class _LLM:
        def invoke(self, msgs):
            return _Msg(content)
    return _LLM()


# ==================== 生成链（fake 注入，零网络） ====================

def test_fields_unchanged_hash_skips(uid):
    """源变检测：ai_fields_hash 与正文一致 → 不重烧 LLM"""
    from yuanai_core.pure.vault_note import note_body_hash
    from api.v1.planet.note_fields import run_note_fields
    content = "这是笔记正文。" * 30
    nid = _note(uid, content)
    db = get_db()
    db.set_note_ai_fields(nid, uid, "旧摘要", "旧标签", note_body_hash(content, 0))
    r = run_note_fields(uid, nid)
    assert r["skipped"] == "unchanged"
    _cleanup(uid)


def test_fields_llm_success(uid, monkeypatch):
    from api.v1.planet.note_fields import run_note_fields
    content = "这是笔记正文内容。" * 30
    nid = _note(uid, content)
    monkeypatch.setattr("api.v1.db_helpers.check_daily_quota", lambda k, limit: True)
    monkeypatch.setattr("yuanai_core.core.lc.get_llm",
                        lambda *a, **kw: _fake_llm(json.dumps(
                            {"summary": "一句话摘要", "tags": "数据分析,建模"},
                            ensure_ascii=False)))
    r = run_note_fields(uid, nid)
    assert r["filled"] is True
    note = get_db().get_note(nid, uid)
    assert note["summary"] == "一句话摘要"
    assert note["tags"] == "数据分析,建模"
    assert note["ai_fields_hash"]  # 哈希锚点已写
    _cleanup(uid)


def test_fields_guards(uid, monkeypatch):
    from api.v1.planet.note_fields import run_note_fields
    # 过短
    nid = _note(uid, "太短")
    assert run_note_fields(uid, nid)["skipped"] == "too_short"
    # 坏 JSON
    nid2 = _note(uid, "内容" * 60)
    monkeypatch.setattr("api.v1.db_helpers.check_daily_quota", lambda k, limit: True)
    monkeypatch.setattr("yuanai_core.core.lc.get_llm",
                        lambda *a, **kw: _fake_llm("不是 JSON"))
    assert run_note_fields(uid, nid2)["skipped"] == "bad_json"
    # LLM 异常
    class _Boom:
        def invoke(self, msgs):
            raise RuntimeError("boom")
    monkeypatch.setattr("yuanai_core.core.lc.get_llm", lambda *a, **kw: _Boom())
    assert run_note_fields(uid, nid2)["skipped"] == "llm_error"
    _cleanup(uid)


# ==================== 端点（真实 DB） ====================

def test_verify_toggle_and_get_note_fields(client, user_headers, uid):
    """复审徽章：点亮/撤销 + get_note 回传 tags/verified"""
    _cleanup(uid)
    db = get_db()
    nid = db.add_note(uid, 0, 0, "复审测试", "内容" * 30, source="user")
    db.set_note_ai_fields(nid, uid, "摘要", "标签A,标签B", "h")

    r = client.post(f"/api/v1/planet/notes/{nid}/verify", json={"verified": True},
                    headers=user_headers)
    assert r.status_code == 200, r.text
    assert r.json()["verified"] is True

    note = client.get(f"/api/v1/planet/notes/{nid}", headers=user_headers).json()["note"]
    assert note["verified"] is True
    assert note["tags"] == "标签A,标签B"
    assert note["summary"] == "摘要"

    # 撤销
    r = client.post(f"/api/v1/planet/notes/{nid}/verify", json={"verified": False},
                    headers=user_headers)
    assert r.json()["verified"] is False
    # 归属：他人笔记 404
    other_uid = uid + 9999
    nid2 = db.add_note(other_uid, 0, 0, "他人", "内容" * 10)
    try:
        r = client.post(f"/api/v1/planet/notes/{nid2}/verify", json={"verified": True},
                        headers=user_headers)
        assert r.status_code == 404
    finally:
        with db.session() as sess:
            sess.query(PlanetNote).filter_by(id=nid2).delete()
            sess.commit()
    _cleanup(uid)
