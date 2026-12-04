# -*- coding: utf-8 -*-
"""T36 C2（2026-12-04）：桥接流级集成——斜杠命令展开 / 新会话在锁与子进程
之前处理（零网络零子进程：坏命令不占会话锁、不烧模型；纯逻辑单测见
test_bridge_interaction.py）"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))  # noqa: E402
sys.stdout.reconfigure(encoding='utf-8')

from agent import claude_bridge as cb  # noqa: E402
from yuanai_core.core.schemas import ChatRequest, done as ev_done  # noqa: E402


def _req(prompt, sid="s1", rid="r1"):
    return ChatRequest(request_id=rid, session_id=sid, user_id=1,
                       messages=[{"role": "user", "content": prompt}])


def _make_handler(tmp_path):
    h = cb.ClaudeBridgeHandler(ws_send=None, server_url="", agent_id="1",
                               agent_token="", sdk_mode=False)
    # 会话映射指向临时文件：不碰真实 data/claude_sessions.json
    from agent.claude_bridge import SessionStore
    h._sessions = SessionStore(str(tmp_path / "claude_sessions.json"))
    h._sessions.load()
    return h


async def _collect(agen):
    out = []
    async for ev in agen:
        out.append(ev)
    return out


def _stub_run_query(monkeypatch, captured):
    """打桩 _run_query：捕获展开后的 prompt，直接 done（不 spawn 子进程）"""
    async def fake_run_query(self, req, rid, prompt, lock_key=""):
        captured.append(prompt)
        yield ev_done("ok", "", rid)

    monkeypatch.setattr(cb.ClaudeBridgeHandler, "_run_query", fake_run_query)


def test_stream_unknown_command_returns_human_error(tmp_path):
    h = _make_handler(tmp_path)
    events = asyncio.run(_collect(h.stream(_req("/nope"))))
    assert len(events) == 1
    assert events[0].type == "error"
    assert "未知命令 /nope" in events[0].data and "/help" in events[0].data


def test_stream_clear_resets_session_mapping(tmp_path):
    h = _make_handler(tmp_path)
    h._sessions.put("s1", "claude-uuid-1")  # 预置旧映射

    events = asyncio.run(_collect(h.stream(_req("/clear"))))
    assert len(events) == 1
    assert events[0].type == "done"
    assert "新会话" in events[0].data["display_content"]
    assert h._sessions.get("s1") is None  # 映射已清


def test_stream_clear_with_args_is_error(tmp_path):
    h = _make_handler(tmp_path)
    events = asyncio.run(_collect(h.stream(_req("/clear all"))))
    assert len(events) == 1
    assert events[0].type == "error" and "不带参数" in events[0].data


def test_stream_expands_project_command(tmp_path, monkeypatch):
    # 项目命令目录 + 桥接工作目录指向 tmp（_project_root 每次 spawn 重新解析）
    cmds = tmp_path / ".claude" / "commands"
    cmds.mkdir(parents=True)
    (cmds / "deploy.md").write_text("执行部署 $ARGUMENTS 到 $1", encoding="utf-8")
    monkeypatch.setattr(cb, "_project_root", lambda: str(tmp_path))
    h = _make_handler(tmp_path)
    captured = []
    _stub_run_query(monkeypatch, captured)

    events = asyncio.run(_collect(h.stream(_req("/deploy 生产 华东"))))
    assert captured == ["执行部署 生产 华东 到 生产"]
    assert events[-1].type == "done"


def test_stream_help_is_expanded_not_error(tmp_path, monkeypatch):
    h = _make_handler(tmp_path)
    captured = []
    _stub_run_query(monkeypatch, captured)

    events = asyncio.run(_collect(h.stream(_req("/help"))))
    assert captured and "可用斜杠命令" in captured[0]
    assert events[-1].type == "done"


def test_stream_plain_prompt_untouched(tmp_path, monkeypatch):
    h = _make_handler(tmp_path)
    captured = []
    _stub_run_query(monkeypatch, captured)

    events = asyncio.run(_collect(h.stream(_req("帮我看看 main.py"))))
    assert captured == ["帮我看看 main.py"]
    assert events[-1].type == "done"


def test_bridge_system_prompt_contains_question_convention():
    """提问约定进共享桥接系统提示（终端 CLI 与云端桥接同一份约束）"""
    from agent.claude_loop import bridge_system_prompt
    from agent.bridge_interaction import question_convention_prompt
    assert question_convention_prompt() in bridge_system_prompt()
