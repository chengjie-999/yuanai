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
    # T37 C1：stream 开头恒先报 cwd 事件，业务事件随后
    assert len(events) == 2 and events[0].type == "cwd"
    assert events[1].type == "error"
    assert "未知命令 /nope" in events[1].data and "/help" in events[1].data


def test_stream_clear_resets_session_mapping(tmp_path):
    h = _make_handler(tmp_path)
    h._sessions.put("s1", "claude-uuid-1")  # 预置旧映射

    events = asyncio.run(_collect(h.stream(_req("/clear"))))
    assert len(events) == 2 and events[0].type == "cwd"
    assert events[1].type == "done"
    assert "新会话" in events[1].data["display_content"]
    assert h._sessions.get("s1") is None  # 映射已清


def test_stream_clear_with_args_is_error(tmp_path):
    h = _make_handler(tmp_path)
    events = asyncio.run(_collect(h.stream(_req("/clear all"))))
    assert len(events) == 2 and events[0].type == "cwd"
    assert events[1].type == "error" and "不带参数" in events[1].data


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


def test_bridge_system_prompt_contains_git_init_convention():
    """T37 C2（2026-12-04）：git 自建库约定进共享桥接系统提示——
    非 git 仓库先 git init 再提交（init 无需审批，commit 需云端审批）"""
    from agent.claude_loop import bridge_system_prompt
    prompt = bridge_system_prompt()
    assert "不是 git 仓库时先 git init 自行建库" in prompt
    assert "git init 无需审批" in prompt


def test_decision_branch_resolves_pending_future(tmp_path):
    """T36-C5 live 审批验证回归（2026-12-04）：stream() 决议分支按
    decision_id 取出挂起 Future 并 set_result(bool)——决议链路云端配对段。
    真 bug 教训：该段从无集成测试，bool 透传错配藏在 _wait_decision_future。"""
    async def scenario():
        h = _make_handler(tmp_path)
        fut = asyncio.get_running_loop().create_future()
        h._pending_approvals["didabcdef12"] = fut
        req = ChatRequest(request_id="rd1", session_id="s1", user_id=1,
                          messages=[], decision={"decision_id": "didabcdef12",
                                                 "approve": True})
        out = await _collect(h.stream(req))
        # T37 C1：决议分支同样先报 cwd（前端每轮都有新鲜目录）
        assert len(out) == 2 and out[0].type == "cwd"
        assert out[1].type == "done"
        assert fut.result() is True  # 决议 bool 已写入等待方

    asyncio.run(scenario())


def test_wait_decision_future_maps_bool_to_string(tmp_path):
    """T36-C5 live 审批验证修复（2026-12-04）：_wait_decision_future 必须把
    决议 Future 的 bool 映射回 "approve"/"deny" 字符串——SDK loop 的
    _wait_decision 只认字符串（True not in ("approve","deny") → None →
    同意也全部误判「超时 deny」）。live 验证实测抓到的真 bug。"""
    async def scenario():
        h = _make_handler(tmp_path)
        sent = []
        h._ws_send = sent.append
        # approve 路径：决议侧写 True → 返回 "approve"
        task = asyncio.create_task(
            h._wait_decision_future("did11111111", "Bash", "git commit -m v2", "r9"))
        await asyncio.sleep(0.05)
        h._pending_approvals.pop("did11111111").set_result(True)
        assert await asyncio.wait_for(task, timeout=5) == "approve"
        # deny 路径：决议侧写 False → 返回 "deny"
        task2 = asyncio.create_task(
            h._wait_decision_future("did22222222", "Bash", "git commit -m v3", "r9"))
        await asyncio.sleep(0.05)
        h._pending_approvals.pop("did22222222").set_result(False)
        assert await asyncio.wait_for(task2, timeout=5) == "deny"
        # approval 事件确已外发（前端卡片数据源）
        assert any(getattr(e, "type", "") == "approval" for e in sent)

    asyncio.run(scenario())
