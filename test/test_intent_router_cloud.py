"""T30 P2-10 C3 云端第一跳意图决策测试（2026-12-01）

覆盖：
- _build_intent_decision 生成矩阵：direct→None / 规则高置信不调 judge（judge
  抛错证伪）/ 长低置信 LLM 兜底→llm+ok / 兜底开关关→rule+disabled / judge
  失败→rule+failed / 生成异常→None
- _judge_intent_llm：组名解析 / 超时 / 异常
- /chat/stream 集成（桥接 fake 捕获 payload + done 事件终止流）：声明
  cloud_intent_v1 feature 下发决策；无 feature（旧 exe 双态）/ 离线 /
  @定向子智能体 / cloud / force_cloud / 娱乐模式 / 空 prompt 不生成；
  INTENT_ROUTER_ENABLED=0 熔断生效
"""
import asyncio
import json

import pytest

from yuanai_core.pure.intent_router import AGENT_FEATURE_CLOUD_INTENT

# 规则高置信样本：data_task 3 关键词命中、9 字短消息 → 跳过兜底
RULE_PROMPT = "帮我分析这个数据集"
# 长低置信样本：23 字、零意图关键词、零模式信号（不能含「故事」等娱乐词——
# route_chat_mode 会把讲故事踢去娱乐模式 cloud 不桥接）→ general_chat 0.0
# → 需要 LLM 兜底
LLM_PROMPT = "这个周末我打算去图书馆看书，你有什么好的推荐吗"
# direct 直接命令（本地永远最优先，云端不下发）
DIRECT_PROMPT = "200+300"


def _lines(resp_text):
    return [json.loads(l[6:]) for l in resp_text.splitlines() if l.startswith("data: ")]


def _setup_bridge_fake(monkeypatch, chat_router, agent_router, judge=None,
                       forward=None):
    """monkeypatch get_llm/stream_agent_events/forward_to_agent。fake forward
    捕获 payload 并向 pending queue put done 事件终止桥接流（同
    test_chat_backend._setup_fake 套路 + 队列终止，否则 _bridge_sse 挂 300s）"""
    captured = {"calls": 0, "payload": None}

    def _fake_get_llm(*a, **kw):
        return object()

    async def _fake_stream(llm, messages, tools, **kwargs):
        yield {"type": "done", "data": ""}

    async def _default_forward(user_id, payload):
        captured["calls"] += 1
        captured["payload"] = payload
        rid = payload.get("request_id", "")
        if rid:
            await agent_router.get_pending_queue(rid).put(
                {"type": "done", "data": "", "request_id": rid})
        return rid

    monkeypatch.setattr(chat_router, "get_llm", _fake_get_llm)
    monkeypatch.setattr(chat_router, "stream_agent_events", _fake_stream)
    monkeypatch.setattr(agent_router, "forward_to_agent", forward or _default_forward)
    if judge is not None:
        monkeypatch.setattr(chat_router, "_judge_intent_llm", judge)
    return captured


def _gate_online(monkeypatch, agent_router, features):
    """模拟对端在线 + 声明指定 features（object() 作 ws 占位，仅判非 None）"""
    monkeypatch.setattr(agent_router, "get_agent_with_features",
                        lambda uid: (object(), set(features)))


def _post_stream(client, headers, **overrides):
    body = {
        "model": "deepseek-flash", "prompt": "测试", "history": [],
        "system_prompt": "x", "session_id": "s_t30c3", "chat_backend": "auto",
    }
    body.update(overrides)
    return client.post("/api/v1/chat/stream", json=body, headers=headers)


# ---------------- _build_intent_decision 生成矩阵 ----------------

def test_decision_direct_returns_none():
    from api.v1.chat import router as chat_router
    assert asyncio.run(chat_router._build_intent_decision(DIRECT_PROMPT)) is None


def test_decision_rule_short_message_no_judge(monkeypatch):
    """短消息规则命中 → rule+not_needed，不调 judge（judge 抛错证伪）"""
    from api.v1.chat import router as chat_router

    async def _boom(prompt):
        raise AssertionError("规则高置信路径不应调 LLM 兜底")

    monkeypatch.setattr(chat_router, "_judge_intent_llm", _boom)
    d = asyncio.run(chat_router._build_intent_decision(RULE_PROMPT))
    assert d["source"] == "rule" and d["fallback"] == "not_needed"
    assert d["intent"] == "data_task" and d["v"] == 1 and d["rules_version"] == 1
    assert d["confidence"] == 1.0


def test_decision_rule_high_conf_long_no_judge(monkeypatch):
    """长消息但置信 ≥0.4 → 同样跳过兜底（needs_fallback_llm 双条件）"""
    from api.v1.chat import router as chat_router

    async def _boom(prompt):
        raise AssertionError("高置信长消息不应调 LLM 兜底")

    monkeypatch.setattr(chat_router, "_judge_intent_llm", _boom)
    d = asyncio.run(chat_router._build_intent_decision(
        "帮我分析这个数据集的统计信息，做个图表看看"))
    assert d["source"] == "rule" and d["fallback"] == "not_needed"
    assert d["intent"] == "data_task"


def test_decision_llm_fallback_ok(monkeypatch):
    from api.v1.chat import router as chat_router

    async def _judge(prompt):
        return "crawl_task"

    monkeypatch.setattr(chat_router, "_judge_intent_llm", _judge)
    d = asyncio.run(chat_router._build_intent_decision(LLM_PROMPT))
    assert d["source"] == "llm" and d["fallback"] == "ok"
    assert d["intent"] == "crawl_task" and d["confidence"] == 0.7


def test_decision_llm_switch_off_disabled(monkeypatch):
    """兜底开关关 → rule+disabled（消费端不偷偷兜底），judge 不调"""
    import config.settings as settings
    from api.v1.chat import router as chat_router

    async def _boom(prompt):
        raise AssertionError("开关关闭时不应调 judge")

    monkeypatch.setattr(settings, "INTENT_ROUTER_LLM", False)
    monkeypatch.setattr(chat_router, "_judge_intent_llm", _boom)
    d = asyncio.run(chat_router._build_intent_decision(LLM_PROMPT))
    assert d["source"] == "rule" and d["fallback"] == "disabled"
    assert d["intent"] == "general_chat"


def test_decision_judge_fails_fallback_failed(monkeypatch):
    """长低置信 judge 返回 None（超时/不可解析）→ rule+failed（本地补兜底）"""
    from api.v1.chat import router as chat_router

    async def _judge(prompt):
        return None

    monkeypatch.setattr(chat_router, "_judge_intent_llm", _judge)
    d = asyncio.run(chat_router._build_intent_decision(LLM_PROMPT))
    assert d["source"] == "rule" and d["fallback"] == "failed"
    assert d["intent"] == "general_chat"


def test_decision_exception_returns_none(monkeypatch):
    """生成异常 → None 不下发（本地 legacy 完整兜底）"""
    from api.v1.chat import router as chat_router
    from yuanai_core.pure import intent_router as ir

    def _boom(m):
        raise RuntimeError("classifier down")

    monkeypatch.setattr(ir, "match_direct", _boom)
    assert asyncio.run(chat_router._build_intent_decision("随便说点什么")) is None


# ---------------- _judge_intent_llm ----------------

def test_judge_intent_llm_parses_group(monkeypatch):
    from api.v1.chat import router as chat_router

    class _Resp:
        content = "data_task"

    class _LLM:
        async def ainvoke(self, messages):
            return _Resp()

    monkeypatch.setattr(chat_router, "get_llm", lambda *a, **k: _LLM())
    assert asyncio.run(chat_router._judge_intent_llm("随便")) == "data_task"


def test_judge_intent_llm_timeout(monkeypatch):
    import config.settings as settings
    from api.v1.chat import router as chat_router

    class _Slow:
        async def ainvoke(self, messages):
            await asyncio.sleep(0.2)
            raise AssertionError("超时后不应到达")

    monkeypatch.setattr(chat_router, "get_llm", lambda *a, **k: _Slow())
    monkeypatch.setattr(settings, "INTENT_ROUTER_LLM_TIMEOUT", 0.05)
    assert asyncio.run(chat_router._judge_intent_llm("随便")) is None


def test_judge_intent_llm_exception(monkeypatch):
    from api.v1.chat import router as chat_router

    class _Boom:
        async def ainvoke(self, messages):
            raise RuntimeError("api down")

    monkeypatch.setattr(chat_router, "get_llm", lambda *a, **k: _Boom())
    assert asyncio.run(chat_router._judge_intent_llm("随便")) is None


# ---------------- /chat/stream 集成：下发与不触发矩阵 ----------------

def test_stream_feature_declared_sends_rule_decision(client, auth_headers, monkeypatch):
    """声明 cloud_intent_v1 + 规则高置信 → intent_decision 随 payload 下发"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    async def _boom(prompt):
        raise AssertionError("规则高置信路径不应调 LLM 兜底")

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router, judge=_boom)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt=RULE_PROMPT)
    assert resp.status_code == 200
    assert any(e["type"] == "done" for e in _lines(resp.text))
    d = captured["payload"]["intent_decision"]
    assert d["source"] == "rule" and d["fallback"] == "not_needed"
    assert d["intent"] == "data_task" and d["v"] == 1 and d["rules_version"] == 1


def test_stream_llm_fallback_sends_llm_decision(client, auth_headers, monkeypatch):
    """长低置信 + 兜底成功 → llm+ok、confidence 0.7 下发"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    async def _judge(prompt):
        return "crawl_task"

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router, judge=_judge)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt=LLM_PROMPT)
    assert resp.status_code == 200
    d = captured["payload"]["intent_decision"]
    assert d["source"] == "llm" and d["fallback"] == "ok"
    assert d["intent"] == "crawl_task" and d["confidence"] == 0.7


def test_stream_judge_failed_sends_rule_failed(client, auth_headers, monkeypatch):
    """长低置信兜底失败 → rule+failed 下发（本地消费矩阵补兜底）"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    async def _judge(prompt):
        return None

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router, judge=_judge)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt=LLM_PROMPT)
    assert resp.status_code == 200
    d = captured["payload"]["intent_decision"]
    assert d["source"] == "rule" and d["fallback"] == "failed"
    assert d["intent"] == "general_chat"


def test_stream_no_feature_no_decision(client, auth_headers, monkeypatch):
    """在线但未声明 feature（旧 exe 双态）→ 不生成，payload 无 intent_decision 键"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [])
    resp = _post_stream(client, auth_headers, prompt=RULE_PROMPT)
    assert resp.status_code == 200
    assert captured["payload"] is not None
    assert "intent_decision" not in captured["payload"]


def test_stream_offline_no_decision(client, auth_headers, monkeypatch):
    """Agent 离线 → 不生成；auto 模式回退云端流正常终止"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    async def _forward_offline(user_id, payload):
        captured["payload"] = payload
        return None

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router,
                                  forward=_forward_offline)
    monkeypatch.setattr(agent_router, "get_agent_with_features",
                        lambda uid: (None, set()))
    resp = _post_stream(client, auth_headers, prompt=RULE_PROMPT)
    assert resp.status_code == 200
    assert captured["payload"] is not None
    assert "intent_decision" not in captured["payload"]
    assert any(e["type"] == "done" for e in _lines(resp.text))


def test_stream_targeted_no_decision(client, auth_headers, monkeypatch):
    """@定向子智能体 → 桥接照走但不生成决策"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt=RULE_PROMPT,
                        target_agent="automation")
    assert resp.status_code == 200
    assert "intent_decision" not in captured["payload"]


def test_stream_cloud_backend_no_bridge(client, auth_headers, monkeypatch):
    """chat_backend=cloud → 不桥接不生成（forward 不被调用）"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt=RULE_PROMPT, chat_backend="cloud")
    assert resp.status_code == 200
    assert captured["calls"] == 0 and captured["payload"] is None


def test_stream_force_cloud_no_bridge(client, auth_headers, monkeypatch):
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt=RULE_PROMPT, force_cloud=True)
    assert resp.status_code == 200
    assert captured["calls"] == 0 and captured["payload"] is None


def test_stream_entertainment_no_bridge(client, auth_headers, monkeypatch):
    """娱乐模式强制 cloud → 不桥接不生成。注意 prompt 须含娱乐信号
    （工作类 prompt 会被 route_chat_mode 单向拉回 work 模式）"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt="讲个笑话给我听吧",
                        chat_mode="entertainment")
    assert resp.status_code == 200
    assert captured["calls"] == 0 and captured["payload"] is None


def test_stream_empty_prompt_no_decision(client, auth_headers, monkeypatch):
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt="")
    assert resp.status_code == 200
    assert captured["payload"] is not None
    assert "intent_decision" not in captured["payload"]


def test_stream_direct_prompt_no_decision(client, auth_headers, monkeypatch):
    """direct 命令（200+300）本地永远最优先——云端不下发决策"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    resp = _post_stream(client, auth_headers, prompt=DIRECT_PROMPT)
    assert resp.status_code == 200
    assert captured["payload"] is not None
    assert "intent_decision" not in captured["payload"]


def test_stream_router_disabled_fuse(client, auth_headers, monkeypatch):
    """INTENT_ROUTER_ENABLED=0 熔断 → 不生成决策"""
    if not auth_headers:
        pytest.skip("需要有效登录凭据")
    import config.settings as settings
    from api.v1.agent import router as agent_router
    from api.v1.chat import router as chat_router

    captured = _setup_bridge_fake(monkeypatch, chat_router, agent_router)
    _gate_online(monkeypatch, agent_router, [AGENT_FEATURE_CLOUD_INTENT])
    monkeypatch.setattr(settings, "INTENT_ROUTER_ENABLED", False)
    resp = _post_stream(client, auth_headers, prompt=RULE_PROMPT)
    assert resp.status_code == 200
    assert captured["payload"] is not None
    assert "intent_decision" not in captured["payload"]
