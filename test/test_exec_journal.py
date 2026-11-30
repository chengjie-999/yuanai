"""SSE 按 target 分流测试（T30 P0-3，2026-11-30；方案 agent-relations-2026-11 §5.3）

_exec_event_route：委派执行事件（工具卡/进度/产物）判定路由——主对话 SSE
只收任务卡事件，执行内容捕获进 journal 由 flush_call 落执行窗口会话。
_flush_open_calls：流异常收尾（cancelled 终态 + 日志 flush 兜底）。
flush 的 DB 落库链在用例中 monkeypatch（记账链不参与纯逻辑验证）。
"""

from api.v1.chat.router import _exec_event_route, _flush_open_calls
from api.v1.chat import exec_journal


def _mk_journal(task_id="c1111", agent="claude"):
    return {"task_id": task_id, "agent": agent, "tool": "delegate_to_claude_agent",
            "args": '{"prompt": "写个测试"}', "images": [], "dash_url": "", "htmls": []}


def test_delegate_tool_start_captures_journal():
    open_map = {"claude": "c9999"}
    journals = {}
    routed = _exec_event_route(
        {"type": "tool_start",
         "data": {"name": "delegate_to_claude_agent", "args": '{"prompt": "x"}'}},
        open_map, journals, 1, "s", "帮我写代码", [])
    assert routed is True
    assert journals["claude"]["task_id"] == "c9999"
    assert journals["claude"]["agent"] == "claude"
    assert journals["claude"]["args"] == '{"prompt": "x"}'


def test_delegate_tool_start_double_fire_reuses_journal():
    # LangGraph v2 同调用双发 start → 复用首个 journal，不新开
    open_map = {"claude": "c9999"}
    journals = {"claude": _mk_journal("c9999")}
    routed = _exec_event_route(
        {"type": "tool_start",
         "data": {"name": "delegate_to_claude_agent", "args": '{"prompt": "x"}'}},
        open_map, journals, 1, "s", "帮我写代码", [])
    assert routed is True
    assert list(journals.keys()) == ["claude"]


def test_delegate_tool_end_flushes_and_pops(monkeypatch):
    calls = []
    monkeypatch.setattr(exec_journal, "flush_call",
                        lambda db, uid, j, p, imgs: calls.append((uid, j, p)) or {
                            "win_sid": "w1", "summary": "采集完成",
                            "artifacts": {"images": [], "dashboard": "", "htmls": []}})
    open_map = {"automation": "c2222"}
    journals = {"automation": _mk_journal("c2222", "automation")}
    routed = _exec_event_route(
        {"type": "tool_end",
         "data": {"name": "delegate_to_automation_agent", "output": "采集完成",
                  "is_error": False}},
        open_map, journals, 1, "s", "帮我采集", [])
    assert isinstance(routed, dict)  # P0-4：flush 结果返回调用方附着终态事件
    assert routed["summary"] == "采集完成"
    assert journals == {}  # 已收尾弹出
    assert len(calls) == 1
    uid, j, p = calls[0]
    assert uid == 1 and p == "帮我采集"
    assert j["result"] == "采集完成" and j["is_error"] is False


def test_delegate_tool_end_without_journal_suppressed_no_flush(monkeypatch):
    calls = []
    monkeypatch.setattr(exec_journal, "flush_call", lambda *a, **k: calls.append(a) or {})
    routed = _exec_event_route(
        {"type": "tool_end",
         "data": {"name": "delegate_to_claude_agent", "output": "x"}},
        {"claude": "c3333"}, {}, 1, "s", "p", [])
    assert routed is True  # 双发 end 也抑制：主对话不渲染委派卡
    assert calls == []


def test_progress_sender_in_journals_suppressed():
    journals = {"claude": _mk_journal()}
    routed = _exec_event_route(
        {"type": "progress",
         "data": {"current": 1, "total": 4, "message": "执行中", "sender": "claude"}},
        {}, journals, 1, "s", "p", [])
    assert routed is True


def test_progress_sender_unknown_passthrough():
    journals = {"claude": _mk_journal()}
    routed = _exec_event_route(
        {"type": "progress",
         "data": {"current": 1, "total": 4, "message": "执行中", "sender": "automation"}},
        {}, journals, 1, "s", "p", [])
    assert routed is False
    routed = _exec_event_route(
        {"type": "progress", "data": {"current": 1, "total": 4, "message": "执行中"}},
        {}, journals, 1, "s", "p", [])
    assert routed is False  # 统筹自身进度（无 sender）照常直传


def test_image_event_single_journal_attached():
    journals = {"claude": _mk_journal()}
    routed = _exec_event_route({"type": "image", "data": "data:image/png;base64,AAA"},
                               {}, journals, 1, "s", "p", [])
    assert routed is True
    assert journals["claude"]["images"] == ["data:image/png;base64,AAA"]


def test_image_event_no_or_multiple_journals_passthrough():
    routed = _exec_event_route({"type": "image", "data": "data:image/png;base64,AAA"},
                               {}, {}, 1, "s", "p", [])
    assert routed is False
    journals = {"claude": _mk_journal(), "automation": _mk_journal("c4444", "automation")}
    routed = _exec_event_route({"type": "image", "data": "data:image/png;base64,AAA"},
                               {}, journals, 1, "s", "p", [])
    assert routed is False  # 归属不唯一时不抢归属，照常直传


def test_dashboard_event_attached_to_single_journal():
    journals = {"automation": _mk_journal("c5555", "automation")}
    routed = _exec_event_route(
        {"type": "dashboard",
         "data": {"session_id": "s", "dashboard_html": "/api/v1/data/dashboard-html/abc123"}},
        {}, journals, 1, "s", "p", [])
    assert routed is True
    assert journals["automation"]["dash_url"] == "/api/v1/data/dashboard-html/abc123"


def test_dashboard_event_fallback_url():
    journals = {"automation": _mk_journal("c5555", "automation")}
    routed = _exec_event_route(
        {"type": "dashboard", "data": {"session_id": "exec-sid"}},
        {}, journals, 1, "main-sid", "p", [])
    assert routed is True
    assert journals["automation"]["dash_url"] == "/chat/agent/dashboard/exec-sid"


def test_html_event_attached():
    journals = {"automation": _mk_journal("c6666", "automation")}
    routed = _exec_event_route(
        {"type": "html", "data": {"url": "/api/v1/data/html/xyz"}},
        {}, journals, 1, "s", "p", [])
    assert routed is True
    assert journals["automation"]["htmls"] == ["/api/v1/data/html/xyz"]


def test_non_delegate_tool_passthrough():
    routed = _exec_event_route(
        {"type": "tool_start", "data": {"name": "script_descriptive_stats", "args": "{}"}},
        {}, {}, 1, "s", "p", [])
    assert routed is False
    routed = _exec_event_route({"type": "token", "data": "hi"}, {}, {}, 1, "s", "p", [])
    assert routed is False


def test_flush_open_calls_cancels_and_clears(monkeypatch):
    flushed = []
    monkeypatch.setattr(exec_journal, "flush_call",
                        lambda db, uid, j, p, imgs: flushed.append((j, p)) or {})
    open_map = {"claude": "c7777"}
    journals = {"claude": _mk_journal("c7777")}
    tes = _flush_open_calls(open_map, journals, 1, "s", "r1", "帮我写代码", [])
    assert len(tes) == 1
    assert tes[0]["data"]["status"] == "cancelled"
    assert tes[0]["data"]["agent"] == "claude"
    assert tes[0]["data"]["task_id"] == "c7777"
    # P0-4：中断通话同样带摘要/产物/窗口引用（flush 失败时为空值占位）
    assert tes[0]["data"]["summary"] == ""
    assert tes[0]["data"]["artifacts"] == {}
    assert tes[0]["data"]["win_sid"] == ""
    assert open_map == {} and journals == {}
    assert len(flushed) == 1
    j, p = flushed[0]
    assert j["cancelled"] is True and p == "帮我写代码"


def test_flush_open_calls_empty_noop(monkeypatch):
    flushed = []
    monkeypatch.setattr(exec_journal, "flush_call", lambda *a, **k: flushed.append(a) or {})
    tes = _flush_open_calls({}, {}, 1, "s", "r1", "p", [])
    assert tes == [] and flushed == []


def test_meta_content_encoding():
    content = exec_journal._meta_content({"s": "claude", "t": [{"name": "x"}]}, "")
    assert content.startswith("\x00META\x00")
    assert content.endswith("\x00")
    assert '"s": "claude"' in content


def test_summary_of_truncation():
    assert exec_journal._summary_of("短结果") == "短结果"
    long = "字" * 2000
    out = exec_journal._summary_of(long)
    assert len(out) == 1501 and out.endswith("…")


def _note_db():
    class _S:
        def add(self, row): pass
        def commit(self): pass

    class _DB:
        def session(self):
            import contextlib

            @contextlib.contextmanager
            def _ctx():
                yield _S()
            return _ctx()
    return _DB()


def test_write_call_note_text_with_duration_and_artifacts(monkeypatch):
    # P0-5：摘要卡正文补「通话 X 秒 · 产物 N 件」；id/落列与信封协议一致
    from api.v1.chat import router
    rows = []
    monkeypatch.setattr(exec_journal, "_msg_exists", lambda s, sid, mid: False)
    monkeypatch.setattr(exec_journal, "_last_user_turn", lambda s, sid: 3)
    monkeypatch.setattr(router, "_build_ai_chat",
                        lambda sid, row: rows.append((sid, row)) or row)
    from db import cache
    monkeypatch.setattr(cache, "clear_chat_cache", lambda sid: None)

    exec_journal.write_call_note(_note_db(), 1, "main", "cabc", "claude", "w1",
                                 "摘要文本", duration=12,
                                 artifacts={"images": ["a"], "dashboard": "/d",
                                            "htmls": ["h"]})
    assert len(rows) == 1
    sid, row = rows[0]
    assert sid == "main"
    assert row["msg_id"] == "ncabc"
    assert row["type"] == "note" and row["sender"] == "orchestrator"
    assert row["turn"] == 4
    assert "通话 12 秒" in row["content"]
    assert "产物 3 件" in row["content"]
    assert '"wk": "claude"' in row["content"]


def test_write_call_note_no_duration_no_artifacts(monkeypatch):
    from api.v1.chat import router
    rows = []
    monkeypatch.setattr(exec_journal, "_msg_exists", lambda s, sid, mid: False)
    monkeypatch.setattr(exec_journal, "_last_user_turn", lambda s, sid: 1)
    monkeypatch.setattr(router, "_build_ai_chat",
                        lambda sid, row: rows.append((sid, row)) or row)
    from db import cache
    monkeypatch.setattr(cache, "clear_chat_cache", lambda sid: None)

    exec_journal.write_call_note(_note_db(), 1, "main", "cdef", "automation",
                                 "", "")
    content = rows[0][1]["content"]
    assert "通话" not in content and "产物" not in content
    assert "（无文本输出，详见执行窗口）" in content
    assert '"w"' not in content  # 无窗口引用时不带 w/wk
