# -*- coding: utf-8 -*-
"""T59 生成笔记闭环——笔记工具测试（2026-12-10 用户立项「生成笔记」）

覆盖：gate 分级（get_note_content=L0 / create·update_note=L1）+ 工具闭环
（create 收件箱归属 source=ai / get 精确匹配与相近标题 / update 全文替换+索引
不炸 / 长度护栏 / 远程 Agent 人话错误）+ 知识星球检索工具 get_db 缺导入回归
（2026-11-22 T23-P2 ruff 误删后全链路静默失效，2026-12-10 修复）。
零网络：不触发真实 LLM——AI 字段调度在测试环境开关关闭或 fire-and-forget。
"""

import json

import pytest

from db.session import get_db, PlanetNote, Planet, User


@pytest.fixture()
def uid():
    db = get_db()
    db.register_user("__test_note_tools__", "test1234")
    with db.session() as sess:
        return sess.query(User).filter_by(username="__test_note_tools__").first().id


@pytest.fixture()
def ctx(uid):
    from yuanai_core.rag import current_user_id
    tok = current_user_id.set(uid)
    yield uid
    current_user_id.reset(tok)


def _cleanup(uid: int):
    db = get_db()
    with db.session() as sess:
        sess.query(PlanetNote).filter_by(user_id=uid).delete()
        sess.query(Planet).filter_by(user_id=uid).delete()
        sess.commit()


# ==================== gate 分级 ====================

def test_gate_levels():
    from yuanai_core.pure.tool_gate import gate
    assert gate("get_note_content")["level"] == "L0" and not gate("get_note_content")["ask"]
    assert gate("create_note")["level"] == "L1" and not gate("create_note")["ask"]
    assert gate("update_note")["level"] == "L1" and not gate("update_note")["ask"]


# ==================== create_note ====================

def test_create_note_roundtrip(ctx, uid):
    from yuanai_core.tools.note_tools import create_note
    try:
        raw = create_note.func("测试笔记A", "## 要点\n内容正文\n```html\n<div>图表</div>\n```")
        o = json.loads(raw)
        assert o["ok"] is True and o["title"] == "测试笔记A" and o["note_id"] > 0
        db = get_db()
        note = db.get_note(o["note_id"], uid)
        assert note["title"] == "测试笔记A"
        assert note["content"].startswith("## 要点")
        assert "```html" in note["content"]          # 富内容围栏块原样保留
        assert note["source"] == "ai"                 # AI 生成标识
        # 收件箱星球归属
        planets = db.list_planets(uid)
        assert any(p["name"] == "收件箱" and p["id"] == note["planet_id"] for p in planets)
    finally:
        _cleanup(uid)


def test_create_note_title_truncate_and_empty(ctx, uid):
    from yuanai_core.tools.note_tools import create_note
    try:
        long_title = "长标题" * 50  # 150 字
        raw = create_note.func(long_title, "正文")
        o = json.loads(raw)
        assert o["ok"] is True and len(o["title"]) == 80  # 标题截断上限
        assert create_note.func("空内容笔记", "   ")  # 正文为空 → 人话错误
    finally:
        _cleanup(uid)


def test_create_note_content_too_long(ctx, uid):
    from yuanai_core.tools.note_tools import create_note
    msg = create_note.func("超长笔记", "长" * 20001)
    assert "正文过长" in msg


def test_create_note_remote_agent_humane(ctx, uid, monkeypatch):
    from yuanai_core.tools import note_tools
    monkeypatch.setattr("yuanai_core.tools._agent_remote.is_remote_agent", lambda: True)
    msg = note_tools.create_note.func("标题", "正文")
    assert "网页端" in msg  # 本地 Agent 无云端库 → 人话引导


# ==================== get_note_content ====================

def test_get_note_content_found_and_similar(ctx, uid):
    from yuanai_core.tools.note_tools import create_note, get_note_content
    try:
        create_note.func("机器学习入门", "笔记一正文")
        create_note.func("机器学习进阶", "笔记二正文")
        raw = get_note_content.func("机器学习入门")
        o = json.loads(raw)
        assert o["ok"] is True and o["content"] == "笔记一正文"
        miss = get_note_content.func("机器学习")        # 非精确 → 相近标题列表
        assert "机器学习入门" in miss and "机器学习进阶" in miss
        assert "没有找到" in get_note_content.func("不存在的笔记")
    finally:
        _cleanup(uid)


# ==================== update_note ====================

def test_update_note_roundtrip(ctx, uid):
    from yuanai_core.tools.note_tools import create_note, update_note
    try:
        nid = json.loads(create_note.func("待修改笔记", "旧内容"))["note_id"]
        raw = update_note.func("待修改笔记", "新内容 ## 已改")
        o = json.loads(raw)
        assert o["ok"] is True and o["note_id"] == nid
        db = get_db()
        note = db.get_note(nid, uid)
        assert note["content"] == "新内容 ## 已改"
        assert note["source"] == "ai"                    # 修改标识可追溯
    finally:
        _cleanup(uid)


def test_update_note_missing_gives_similar(ctx, uid):
    from yuanai_core.tools.note_tools import create_note, update_note
    try:
        create_note.func("数据清洗方法", "正文")
        msg = update_note.func("数据清洗", "改后内容")    # 非精确
        assert "数据清洗方法" in msg
        assert "没有找到" in update_note.func("查无此笔记", "内容")
    finally:
        _cleanup(uid)


# ==================== 检索工具 get_db 回归 ====================

def test_retrieve_planet_knowledge_no_get_db_error(ctx, uid):
    """回归锁：2026-11-22 T23-P2 删函数内 get_db 导入（且建库起从未在模块
    作用域）→ _user_planet_sources NameError → 检索全链路静默失效。"""
    from yuanai_core.tools.planet_tool import retrieve_planet_knowledge
    try:
        msg = retrieve_planet_knowledge.func("任意关键词")
        assert "get_db" not in msg          # 不再报 NameError
        assert "暂时不可用" not in msg
    finally:
        _cleanup(uid)
