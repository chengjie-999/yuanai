"""任务卡双流测试（T3，2026-11-21；方案 multi-agent-windows §6 事件双流）

委派工具起止 → task_event（running/done/stopped）——主对话任务卡状态推进
的专门事件流，与 tool 事件并行；执行窗口会话维度由前端 persistSession
双写承载（15s 增量轮询已覆盖跨端可见性）。
"""

from api.v1.chat.router import _task_events


def test_delegate_tool_start_running():
    open_set = set()
    evs = _task_events({"type": "tool_start",
                        "data": {"name": "delegate_to_claude_agent", "args": {"prompt": "x"}}},
                       open_set)
    assert len(evs) == 1
    assert evs[0]["type"] == "task_event"
    assert evs[0]["data"]["status"] == "running"
    assert evs[0]["data"]["agent"] == "claude"
    assert open_set == {"claude"}


def test_delegate_tool_end_done_and_clears_open():
    open_set = {"claude", "automation"}
    evs = _task_events({"type": "tool_end",
                        "data": {"name": "delegate_to_automation_agent"}}, open_set)
    assert len(evs) == 1
    assert evs[0]["data"] == {"status": "done", "agent": "automation",
                              "tool": "delegate_to_automation_agent"}
    assert open_set == {"claude"}  # automation 已收尾，claude 仍在跑


def test_stream_end_stops_open_delegates():
    open_set = {"claude"}
    evs = _task_events({"type": "stream_end", "data": {}}, open_set)
    assert len(evs) == 1
    assert evs[0]["data"] == {"status": "stopped", "agent": "claude"}
    assert open_set == set()


def test_non_delegate_tools_ignored():
    open_set = set()
    evs = _task_events({"type": "tool_start",
                        "data": {"name": "script_descriptive_stats"}}, open_set)
    assert evs == []
    assert open_set == set()
    evs = _task_events({"type": "token", "data": "hi"}, open_set)
    assert evs == []
