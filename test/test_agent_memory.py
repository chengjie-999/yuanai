"""agent 私有层记忆测试（T30 P1-9，2026-12-01；方案 agent-relations-2026-11 §5.4）

存储层（yuanai_core.agent_memory）：索引/主题文件 CRUD + 守卫（字数/slug/
索引行数）+ 注入块口径（统筹读各 agent 索引，非统筹只读自己）。
网页端点（/chat/memory/*，JWT）：概览/清单/读/写/删；/memory/agents 固定段
不被 {agent} 参数路由吞（lessons.md #20 回归）。
agent 拉取端点（/api/v1/agent/agent-memory，设备凭据）：白名单 400。
"""
import json

import pytest


@pytest.fixture
def amem(tmp_path, monkeypatch):
    """把 utils.data_path.root_path 指到临时目录，隔离 data/.yuan/"""
    import utils.data_path as dp
    monkeypatch.setattr(dp, "root_path", lambda: str(tmp_path))
    from yuanai_core import agent_memory
    return agent_memory


# ==================== 存储层 ====================

def test_topic_crud_and_index_maintenance(amem):
    uid = 10001
    r = amem.write_topic(uid, "orchestrator", "用户偏好", "用户喜欢简洁回答，代码注释用中文。")
    assert r["ok"] and r["summary"] == "用户喜欢简洁回答，代码注释用中文。"
    topics = amem.list_topics(uid, "orchestrator")
    assert len(topics) == 1 and topics[0]["slug"] == "用户偏好"
    assert topics[0]["chars"] > 0 and topics[0]["bytes"] > 0
    t = amem.read_topic(uid, "orchestrator", "用户偏好")
    assert t and "简洁回答" in t["text"]
    # 索引维护：更新同 slug 不重复行
    amem.write_topic(uid, "orchestrator", "用户偏好", "用户喜欢极简回答。")
    idx = amem.load_index(uid, "orchestrator")
    assert len(idx) == 1 and "极简回答" in idx[0]
    # 删除：文件 + 索引行都消失
    assert amem.delete_topic(uid, "orchestrator", "用户偏好")["ok"]
    assert amem.list_topics(uid, "orchestrator") == []
    assert amem.load_index(uid, "orchestrator") == []


def test_guards(amem):
    uid = 10002
    # 超 2000 字拒绝
    r = amem.write_topic(uid, "claude", "长文", "字" * 2001)
    assert not r["ok"] and "上限" in r["detail"]
    # slug 非法（路径穿越/超长）
    assert not amem.write_topic(uid, "claude", "../etc", "x")["ok"]
    assert not amem.write_topic(uid, "claude", "a" * 41, "x")["ok"]
    assert not amem.write_topic(uid, "claude", "a/b", "x")["ok"]
    # 未知 agent
    assert not amem.write_topic(uid, "bogus", "t", "x")["ok"]
    assert amem.list_topics(uid, "bogus") == []
    # 空内容
    assert not amem.write_topic(uid, "claude", "t", "  ")["ok"]


def test_inject_context_scope(amem):
    """注入口径：统筹读各 agent 索引；claude 只读自己；截断兜底"""
    uid = 10003
    amem.write_topic(uid, "orchestrator", "项目背景", "在做一个云边协同多智能体平台")
    amem.write_topic(uid, "claude", "代码规范", "提交信息中文，尾注 Claude 署名")
    amem.write_topic(uid, "automation", "浏览器", "浏览器自动化用本机 Edge")
    ctx = amem.inject_context(uid, "orchestrator")
    assert "统筹" in ctx and "Claude Code" in ctx and "自动化" in ctx
    assert "云边协同" in ctx and "提交信息" in ctx and "Edge" in ctx
    ctx2 = amem.inject_context(uid, "claude")
    assert "代码规范" in ctx2
    assert "云边协同" not in ctx2 and "Edge" not in ctx2, "非统筹不得读他人索引"
    assert amem.inject_context(uid, "bogus") == ""
    # 无记忆用户
    assert amem.inject_context(99999, "orchestrator") == ""


def test_stats_and_export(amem):
    uid = 10004
    amem.write_topic(uid, "automation", "任务A", "打开网页填表")
    s = amem.stats(uid)
    assert [a["agent"] for a in s] == ["orchestrator", "claude", "automation"]
    assert s[2]["topics"] == 1 and s[2]["total_bytes"] > 0
    exp = amem.export_all(uid, "automation")
    assert exp["topics"][0]["text"] == "打开网页填表"
    assert len(exp["index"]) == 1


# ==================== 网页端点（JWT） ====================

def _get_test_uid():
    from db.session import get_db, User
    db = get_db()
    sess = db.Session()
    try:
        row = sess.query(User).filter(User.username == "__test_api_user__").first()
        return int(row.id) if row else 0
    finally:
        sess.close()


def test_web_memory_crud_and_route_order(auth_headers, amem):
    """网页记忆页 CRUD 全链 + /memory/agents 不被 {agent} 吞（路由序回归）"""
    uid = _get_test_uid()
    if not uid:
        pytest.skip("测试账号不存在")
    amem.write_topic(uid, "orchestrator", "t9a网页", "网页测试主题")
    from fastapi.testclient import TestClient
    from api.main import app
    c = TestClient(app)
    try:
        # 路由序回归：/memory/agents 必须命中概览端点（被 {agent} 吞会 400 未知智能体）
        r = c.get("/api/v1/chat/memory/agents", headers=auth_headers)
        assert r.status_code == 200, r.text
        agents = r.json()["agents"]
        assert [a["agent"] for a in agents] == ["orchestrator", "claude", "automation"]
        assert agents[0]["label"] == "统筹" and agents[0]["topics"] >= 1
        # 清单
        r = c.get("/api/v1/chat/memory/orchestrator", headers=auth_headers)
        assert r.status_code == 200
        body = r.json()
        assert body["agent"] == "orchestrator"
        assert any(t["slug"] == "t9a网页" for t in body["topics"])
        assert any("t9a网页" in ln for ln in body["index"])
        # 读主题
        r = c.get("/api/v1/chat/memory/orchestrator/t9a网页", headers=auth_headers)
        assert r.status_code == 200 and r.json()["text"] == "网页测试主题"
        # 写/改
        r = c.put("/api/v1/chat/memory/orchestrator/t9a网页",
                  json={"text": "网页测试主题改"}, headers=auth_headers)
        assert r.status_code == 200 and r.json()["ok"]
        # 守卫：超字数 400 / 未知 agent 400
        r = c.put("/api/v1/chat/memory/orchestrator/t9a网页",
                  json={"text": "x" * 2001}, headers=auth_headers)
        assert r.status_code == 400
        r = c.get("/api/v1/chat/memory/bogus", headers=auth_headers)
        assert r.status_code == 400
        # 删
        r = c.delete("/api/v1/chat/memory/orchestrator/t9a网页", headers=auth_headers)
        assert r.status_code == 200 and r.json()["ok"]
        r = c.get("/api/v1/chat/memory/orchestrator/t9a网页", headers=auth_headers)
        assert r.status_code == 404
    finally:
        amem.delete_topic(uid, "orchestrator", "t9a网页")


def test_web_memory_anon_401(amem):
    from fastapi.testclient import TestClient
    from api.main import app
    c = TestClient(app)
    assert c.get("/api/v1/chat/memory/agents").status_code == 401
    assert c.get("/api/v1/chat/memory/orchestrator").status_code == 401
    assert c.put("/api/v1/chat/memory/orchestrator/x", json={"text": "x"}).status_code == 401
    assert c.delete("/api/v1/chat/memory/orchestrator/x").status_code == 401


# ==================== agent 拉取端点（设备凭据） ====================

def test_agent_pull_endpoint(monkeypatch, amem):
    """本地缓存同步源：设备凭据 → 强制绑定用户；agent 白名单 400"""
    from api.v1.agent import router as ar
    monkeypatch.setattr(ar, "_verify_agent_secret", lambda a, s: True)
    monkeypatch.setattr(ar, "resolve_agent_uid", lambda a: 10005)
    amem.write_topic(10005, "claude", "拉取主题", "缓存同步内容")
    r = ar.agent_get_agent_memory(_req({"X-Agent-Id": "9", "X-Agent-Secret": "s"}), agent="claude")
    assert r["ok"] and r["agent"] == "claude"
    assert r["topics"][0]["text"] == "缓存同步内容" and len(r["index"]) == 1
    # 白名单外 400
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as ei:
        ar.agent_get_agent_memory(_req({"X-Agent-Id": "9", "X-Agent-Secret": "s"}), agent="bogus")
    assert ei.value.status_code == 400


class _Req:
    def __init__(self, headers):
        self.headers = headers


def _req(headers):
    return _Req(headers)
