"""通话记录事件测试（T30 P0-1，2026-11-30；方案 agent-relations-2026-11 §5.2）

委派工具起止 → task_event（working/done/failed/cancelled）——主对话通话卡
状态推进的专门事件流，与 tool 事件并行；每条事件同步落库 agent_calls。
"""

from api.v1.chat.router import _task_events


def test_delegate_tool_start_working():
    open_map = {}
    evs = _task_events({"type": "tool_start",
                        "data": {"name": "delegate_to_claude_agent", "args": {"prompt": "x"}}},
                       open_map)
    assert len(evs) == 1
    assert evs[0]["type"] == "task_event"
    assert evs[0]["data"]["status"] == "working"
    assert evs[0]["data"]["agent"] == "claude"
    assert evs[0]["data"]["task_id"].startswith("c")
    assert len(evs[0]["data"]["task_id"]) == 17
    assert open_map == {"claude": evs[0]["data"]["task_id"]}


def test_delegate_tool_start_double_fire_reuses_call():
    # LangGraph v2 同调用双发 start（防重）：不新开 task_id——否则第一行
    # agent_calls 永远 working（2026-11-30 T30 修复）
    open_map = {"claude": "c1111"}
    evs = _task_events({"type": "tool_start",
                        "data": {"name": "delegate_to_claude_agent", "args": {"prompt": "x"}}},
                       open_map)
    assert evs == []
    assert open_map == {"claude": "c1111"}  # 通话 id 不变


def test_delegate_tool_end_done_and_clears_open():
    open_map = {"claude": "c1111", "automation": "c2222"}
    evs = _task_events({"type": "tool_end",
                        "data": {"name": "delegate_to_automation_agent"}}, open_map)
    assert len(evs) == 1
    assert evs[0]["data"] == {"status": "done", "agent": "automation",
                              "tool": "delegate_to_automation_agent", "task_id": "c2222"}
    assert open_map == {"claude": "c1111"}  # automation 已收尾，claude 仍在跑


def test_delegate_tool_end_error_failed():
    open_map = {"automation": "c3333"}
    evs = _task_events({"type": "tool_end",
                        "data": {"name": "delegate_to_automation_agent", "is_error": True}},
                       open_map)
    assert len(evs) == 1
    assert evs[0]["data"]["status"] == "failed"
    assert open_map == {}


def test_tool_end_without_start_no_task_id():
    open_map = {}
    evs = _task_events({"type": "tool_end",
                        "data": {"name": "delegate_to_claude_agent"}}, open_map)
    assert len(evs) == 1
    assert evs[0]["data"]["status"] == "done"
    assert evs[0]["data"]["task_id"] == ""  # 无在飞通话 → 落库层跳过


def test_stream_end_cancels_open_delegates():
    open_map = {"claude": "c4444"}
    evs = _task_events({"type": "stream_end", "data": {}}, open_map)
    assert len(evs) == 1
    assert evs[0]["data"] == {"status": "cancelled", "agent": "claude", "task_id": "c4444"}
    assert open_map == {}


def test_progress_with_sender_updates_open_call():
    open_map = {"automation": "c5555"}
    evs = _task_events({"type": "progress",
                        "data": {"current": 2, "total": 8, "message": "采集第2页",
                                 "sender": "automation"}}, open_map)
    assert len(evs) == 1
    assert evs[0]["data"]["status"] == "working"
    assert evs[0]["data"]["task_id"] == "c5555"
    assert evs[0]["data"]["phase"] == "采集第2页"
    assert evs[0]["data"]["progress"] == {"current": 2, "total": 8, "percent": 25}
    assert open_map == {"automation": "c5555"}  # 在飞通话不清理


def test_progress_zero_total_no_division_error():
    open_map = {"claude": "c6666"}
    evs = _task_events({"type": "progress",
                        "data": {"current": 0, "total": 0, "message": "心跳",
                                 "sender": "claude"}}, open_map)
    assert len(evs) == 1
    assert evs[0]["data"]["progress"]["percent"] == 0


def test_progress_without_sender_or_unknown_agent_ignored():
    open_map = {"claude": "c7777"}
    evs = _task_events({"type": "progress",
                        "data": {"current": 1, "total": 2, "message": "x"}}, open_map)
    assert evs == []
    evs = _task_events({"type": "progress",
                        "data": {"current": 1, "total": 2, "message": "x",
                                 "sender": "automation"}}, open_map)
    assert evs == []


def test_non_delegate_tools_ignored():
    open_map = {}
    evs = _task_events({"type": "tool_start",
                        "data": {"name": "script_descriptive_stats"}}, open_map)
    assert evs == []
    assert open_map == {}
    evs = _task_events({"type": "token", "data": "hi"}, open_map)
    assert evs == []
