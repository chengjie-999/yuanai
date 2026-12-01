"""Agent View 任务列表 API 测试（T30 P1-7，2026-12-01；方案
agent-relations-2026-11 §5.5.3）

GET /chat/calls/by-agent/{agent}：执行窗口「一行一个通话任务」数据源——
agent_calls 按 to_agent 过滤、只查自己、跨会话新→旧；白名单外 400。
GET /chat/calls/stats（T30 P1-8 关系图）：按 to_agent 聚合次数/总时长/
最近通话/执行中数，只算自己，零通话 agent 也返回 0 值。
数据用 db.start_agent_call/finish_agent_call 直写，测完删行不留脏数据。
"""

import pytest


def _get_test_uid():
    from db.session import get_db, User
    db = get_db()
    sess = db.Session()
    try:
        row = sess.query(User).filter(User.username == "__test_api_user__").first()
        return int(row.id) if row else 0
    finally:
        sess.close()


def _cleanup(task_ids, sids=()):
    from db.session import get_db, AgentCall, ChatSession
    db = get_db()
    sess = db.Session()
    try:
        sess.query(AgentCall).filter(AgentCall.task_id.in_(list(task_ids))).delete(
            synchronize_session=False)
        if sids:
            sess.query(ChatSession).filter(ChatSession.session_id.in_(list(sids))).delete(
                synchronize_session=False)
        sess.commit()
    except Exception:
        sess.rollback()
    finally:
        sess.close()


def test_by_agent_lists_own_calls_only(auth_headers):
    """claude 列表只含自己的 claude 通话（新→旧）；automation/他人行不混入；
    会话维度端点（P0-2 重构后回归）同口径"""
    uid = _get_test_uid()
    if not uid:
        pytest.skip("测试账号不存在")
    from db.session import get_db
    db = get_db()
    t1, t2, t3 = "cav07a1", "cav07a2", "cav07a3"
    s1 = db.create_session("AV会话1", user_id=uid)["session_id"]
    s2 = db.create_session("AV会话2", user_id=uid)["session_id"]
    s3 = db.create_session("AV会话3", user_id=uid)["session_id"]
    try:
        db.start_agent_call(t1, uid, s1, "req-cav-1", "claude", "写一个脚本")
        db.start_agent_call(t2, uid, s2, "req-cav-2", "claude", "跑测试")
        db.finish_agent_call(t2, "done", summary="全部通过", artifacts_json='{"images": ["a.png"]}')
        # automation 通话 + 他人（uid+9999）通话：不得出现在 claude 列表
        db.start_agent_call(t3, uid, s3, "req-cav-3", "automation", "自动打开网页")
        db.start_agent_call("cav07a9", uid + 9999, s1, "req-cav-9", "claude", "别人的任务")

        from fastapi.testclient import TestClient
        from api.main import app
        c = TestClient(app)
        r = c.get("/api/v1/chat/calls/by-agent/claude", headers=auth_headers)
        assert r.status_code == 200, r.text
        calls = r.json()["calls"]
        ids = [x["task_id"] for x in calls]
        assert t2 in ids and t1 in ids, "自己的 claude 通话应在列表"
        assert t3 not in ids, "automation 通话混进了 claude 列表"
        assert "cav07a9" not in ids, "他人通话混进了列表"
        assert ids.index(t2) < ids.index(t1), "应新→旧（t2 后建在前）"
        # 行口径：终态行带时长与摘要（任务列表 peek 数据源）
        row = next(x for x in calls if x["task_id"] == t2)
        assert row["status"] == "done" and row["summary"] == "全部通过"
        assert row["duration_seconds"] is not None
        assert row["to_agent"] == "claude" and row["goal"] == "跑测试"
        for k in ("task_id", "from_agent", "status", "phase", "progress",
                  "artifacts_json", "error", "created_at"):
            assert k in row
        # 会话维度端点：同会话通话记录（重构 _agent_call_row 后回归）
        r2 = c.get(f"/api/v1/chat/calls/{s2}", headers=auth_headers)
        assert r2.status_code == 200, r2.text
        assert [x["task_id"] for x in r2.json()["calls"]] == [t2]
    finally:
        _cleanup([t1, t2, t3, "cav07a9"], [s1, s2, s3])


def test_call_stats_aggregates_by_agent(auth_headers):
    """GET /chat/calls/stats（T30 P1-8 关系图数据源）：按 to_agent 聚合
    次数/总时长/最近通话/执行中数；只算自己；零通话 agent 也返回 0 值"""
    uid = _get_test_uid()
    if not uid:
        pytest.skip("测试账号不存在")
    from db.session import get_db
    db = get_db()
    t1, t2, t3 = "cav08a1", "cav08a2", "cav08a3"
    s1 = db.create_session("AV统计1", user_id=uid)["session_id"]
    s2 = db.create_session("AV统计2", user_id=uid)["session_id"]
    try:
        db.start_agent_call(t1, uid, s1, "req-cav-8a", "claude", "任务一")
        # 起止同秒时 duration=0，回拨 started_at 让时长统计有实值可断言
        # （回拨 1h06m：1h05m 整 3900s 会被 int() 浮点截断成 3899 抖动）
        from datetime import timedelta
        from db.session import AgentCall
        sess = db.Session()
        r1 = sess.query(AgentCall).filter(AgentCall.task_id == t1).first()
        r1.started_at = r1.started_at - timedelta(hours=1, minutes=6)
        sess.commit(); sess.close()
        db.finish_agent_call(t1, "done", summary="完成一")
        db.start_agent_call(t2, uid, s1, "req-cav-8b", "claude", "任务二")
        db.finish_agent_call(t2, "failed", error="挂了")
        db.start_agent_call(t3, uid, s2, "req-cav-8c", "automation", "自动任务")
        # 他人通话（含 working 态）不得计入我的统计
        db.start_agent_call("cav08a9", uid + 9999, s1, "req-cav-8d", "claude", "别人的任务")

        from fastapi.testclient import TestClient
        from api.main import app
        c = TestClient(app)
        r = c.get("/api/v1/chat/calls/stats", headers=auth_headers)
        assert r.status_code == 200, r.text
        agents = r.json()["agents"]
        assert [a["agent"] for a in agents] == ["claude", "automation"]
        claude = agents[0]
        assert claude["count"] == 2, "自己的 claude 通话计数"
        assert claude["total_seconds"] >= 3900, "终态通话时长累计（回拨 1h06m）"
        assert claude["last_at"], "最近通话时间"
        assert claude["working"] == 0, "他人 working 行不得计入"
        auto = agents[1]
        assert auto["count"] == 1 and auto["working"] == 1, "automation 执行中计数"
        r = c.get("/api/v1/chat/calls/stats")
        assert r.status_code == 401
    finally:
        _cleanup([t1, t2, t3, "cav08a9"], [s1, s2])


def test_by_agent_unknown_400_and_anon_401(auth_headers):
    from fastapi.testclient import TestClient
    from api.main import app
    c = TestClient(app)
    r = c.get("/api/v1/chat/calls/by-agent/bogus", headers=auth_headers)
    assert r.status_code == 400
    r = c.get("/api/v1/chat/calls/by-agent/claude")
    assert r.status_code == 401
