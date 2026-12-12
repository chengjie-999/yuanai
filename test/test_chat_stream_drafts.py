# -*- coding: utf-8 -*-
"""草稿泄漏修复回归测试（2026-12-12 用户报「气泡里两次重复」）。

根因：工具调用轮（草稿轮）的正文也实时下发给前端，与最终回复拼成重复。
修复口径：正文轮内缓冲，轮末定案——带 tool_calls 的轮次丢弃（不进历史不上屏），
无工具调用的最终回复轮才整体下发。本测试覆盖两条流式路径：
- _deepseek_agent_stream（DeepSeek V4 专用通道，云端直连主路径）
- stream_agent_events 的 LangGraph 分支（豆包等模型）
"""
import asyncio
import types

import pytest

from yuanai_core.core import chat as chat_mod


def _chunk(content="", tool_calls=None, finish=None):
    """构造一个 openai 流式 chunk（SimpleNamespace 形状）"""
    delta = types.SimpleNamespace(
        content=content,
        reasoning_content=None,
        tool_calls=tool_calls,
    )
    return types.SimpleNamespace(usage=None, choices=[
        types.SimpleNamespace(delta=delta, finish_reason=finish)])


def _tc_delta(idx, name, args):
    return types.SimpleNamespace(
        index=idx, id=f"call{idx}",
        function=types.SimpleNamespace(name=name, arguments=args))


class _FakeLlm:
    model_name = "deepseek-v4-pro"
    openai_api_key = types.SimpleNamespace(get_secret_value=lambda: "fake-key")
    openai_api_base = "https://fake"
    temperature = 0.7
    max_tokens = None
    extra_body = {}


def _fake_client(rounds):
    """AsyncOpenAI 替身：create 按轮次弹出 chunk 序列"""
    captured = {"calls": []}

    class _Completions:
        async def create(self, **kwargs):
            captured["calls"].append(kwargs)
            chunks = rounds.pop(0)

            async def gen():
                for c in chunks:
                    yield c
            return gen()

    client = types.SimpleNamespace(chat=types.SimpleNamespace(
        completions=types.SimpleNamespace(create=_Completions().create)))
    return client, captured


def _run(agen):
    events = []
    async def go():
        async for e in agen:
            events.append(e)
    asyncio.run(go())
    return events


def test_deepseek_agent_drops_tool_round_draft(monkeypatch):
    """工具轮正文（草稿）不下发；最终轮正文整体下发；草稿不进模型历史"""
    # 两轮：轮1 = 草稿 + search_web 工具调用；轮2 = 最终回答（无工具）
    rounds = [
        [_chunk(content="这是草稿 ", tool_calls=[_tc_delta(0, "search_web", '{"q":"x"}')]),
         _chunk(finish="tool_calls")],
        [_chunk(content="最终回答"), _chunk(finish="stop")],
    ]
    client, captured = _fake_client(rounds)
    monkeypatch.setattr(chat_mod, "AsyncOpenAI", lambda **kw: client)
    # 记账打桩：单测不写 usage 行
    import yuanai_core.usage as usage_mod
    monkeypatch.setattr(usage_mod, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(usage_mod, "accumulate_llm_usage", lambda *a, **k: None)

    events = _run(chat_mod._deepseek_agent_stream(
        _FakeLlm(), [{"role": "user", "content": "hi"}], [], "deepseek-v4-pro"))

    tokens = "".join(e["data"] for e in events if e["type"] == "token")
    assert tokens == "最终回答", f"草稿泄漏进 token 流: {tokens!r}"
    dones = [e for e in events if e["type"] == "done"]
    assert len(dones) == 1 and dones[0]["data"]["display_content"] == "最终回答"
    # 工具事件照常（草稿轮工具仍执行）
    kinds = [e["type"] for e in events]
    assert "tool_start" in kinds and "tool_end" in kinds
    # 第二轮模型历史：轮1（带 tool_calls 的草稿轮）assistant content=None——
    # 草稿不进历史（与修复前口径一致）；轮2（最终轮）content=最终回答
    msgs2 = captured["calls"][1]["messages"]
    assts = [m for m in msgs2 if m["role"] == "assistant"]
    draft = [m for m in assts if m.get("tool_calls")][0]
    assert draft.get("content") is None
    assert assts[-1].get("content") == "最终回答"


def test_langgraph_stream_drops_tool_round_draft(monkeypatch):
    """LangGraph 分支（豆包）：按 run_id 缓冲、轮末无 tool_calls 才下发"""
    r1, r2 = "run-1", "run-2"
    events_in = [
        {"event": "on_chat_model_stream", "run_id": r1,
         "data": {"chunk": types.SimpleNamespace(content="草稿A", additional_kwargs={})}},
        {"event": "on_chat_model_end", "run_id": r1,
         "data": {"output": types.SimpleNamespace(tool_calls=[types.SimpleNamespace()])}},
        {"event": "on_chat_model_stream", "run_id": r2,
         "data": {"chunk": types.SimpleNamespace(content="最终B", additional_kwargs={})}},
        {"event": "on_chat_model_end", "run_id": r2,
         "data": {"output": types.SimpleNamespace(tool_calls=[])}},
    ]

    class _FakeAgent:
        def astream_events(self, *a, **k):
            async def gen():
                for e in events_in:
                    yield e
            return gen()

    monkeypatch.setattr(chat_mod, "get_langgraph_agent", lambda llm, tools: _FakeAgent())

    class _Doubao:
        model_name = "doubao-pro"

    events = _run(chat_mod.stream_agent_events(_Doubao(), [], [], max_tool_rounds=2))

    tokens = "".join(e["data"] for e in events if e["type"] == "token")
    assert tokens == "最终B", f"草稿泄漏进 token 流: {tokens!r}"
    dones = [e for e in events if e["type"] == "done"]
    assert len(dones) == 1 and dones[0]["data"]["display_content"] == "最终B"
