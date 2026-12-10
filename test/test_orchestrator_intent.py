"""T30 P2-10 C4 本地消费矩阵测试（2026-12-01）

覆盖 _resolve_intent 全矩阵（纯单元，不依赖 langgraph）：
direct 永远优先于云端决策 / 合法决策跳过本地分类与兜底（classifier 置
None + 兜底抛错双重证伪）/ fallback=failed 长低置信本地补兜底 / 本地兜底
也失败用云端规则结果 / fallback=disabled 不偷偷兜底 / 畸形·未知 intent·
非法字段 → 完整 legacy / rules_version 漂移 warning 但仍消费 / 旧 payload
无字段 → legacy 与直接 classifier 逐字节等价 / 空消息。
另覆盖 _llm_fallback_classify 成功解析与失败降级。
"""
import pytest

from yuanai_core.core.schemas import ChatRequest
from yuanai_core.pure.intent_router import (
    RULES_VERSION, IntentMatch,
)
from agent.orchestrator import Orchestrator

# 长低置信样本（23 字、零关键词 → general_chat 0.0，需兜底）
LLM_MSG = "这个周末我打算去图书馆看书，你有什么好的推荐吗"


def _req(intent_decision="__MISSING__", **kw):
    kw = dict(kw)
    if intent_decision != "__MISSING__":
        kw["intent_decision"] = intent_decision
    return ChatRequest(request_id="r1", **kw)


def _decision(intent="data_task", confidence=0.67, source="rule",
              fallback="not_needed", v=1, rules_version=RULES_VERSION):
    return {"v": v, "rules_version": rules_version, "intent": intent,
            "confidence": confidence, "source": source, "fallback": fallback}


@pytest.fixture
def orch():
    return Orchestrator()


# ---------------- 消费矩阵 ----------------

def test_direct_always_wins_over_cloud_decision(orch):
    """direct 命中本地直接执行——即使云端也下发了决策（双保险防御）"""
    intent, source = orch._resolve_intent(
        _req(intent_decision=_decision("data_task", 0.9)), "200+300")
    assert source == "direct" and intent.is_direct


def test_valid_decision_skips_local_classify_and_fallback(orch, monkeypatch):
    """合法决策 → cloud_rule 直接消费；本地分类（classifier 置 None）与
    本地兜底（抛错）都不被调用"""
    from yuanai_core.pure import intent_router as ir
    monkeypatch.setattr(ir, "classifier", None)  # 若走 legacy 会 AttributeError
    monkeypatch.setattr(orch, "_llm_fallback_classify",
                        lambda msg: (_ for _ in ()).throw(
                            AssertionError("决策合法不应本地兜底")))
    intent, source = orch._resolve_intent(
        _req(intent_decision=_decision("data_task", 0.67)), LLM_MSG)
    assert source == "cloud_rule"
    assert intent.group == "data_task" and intent.confidence == 0.67
    assert not intent.is_direct


def test_cloud_llm_source_consumed(orch):
    intent, source = orch._resolve_intent(
        _req(intent_decision=_decision("crawl_task", 0.7, source="llm",
                                       fallback="ok")), LLM_MSG)
    assert source == "cloud_llm"
    assert intent.group == "crawl_task" and intent.confidence == 0.7


def test_fallback_failed_local_retry(orch, monkeypatch):
    """fallback=failed 且长低置信 → 本地补一次兜底 → local_fallback"""
    monkeypatch.setattr(orch, "_llm_fallback_classify",
                        lambda msg: IntentMatch("crawl_task", 0.7))
    intent, source = orch._resolve_intent(
        _req(intent_decision=_decision("general_chat", 0.0, fallback="failed")),
        LLM_MSG)
    assert source == "local_fallback" and intent.group == "crawl_task"


def test_fallback_failed_local_retry_fails_uses_cloud_rule(orch, monkeypatch):
    """本地兜底也失败 → 用云端规则结果（cloud_rule）"""
    monkeypatch.setattr(orch, "_llm_fallback_classify", lambda msg: None)
    intent, source = orch._resolve_intent(
        _req(intent_decision=_decision("general_chat", 0.0, fallback="failed")),
        LLM_MSG)
    assert source == "cloud_rule" and intent.group == "general_chat"


def test_fallback_disabled_no_local_retry(orch, monkeypatch):
    """fallback=disabled → 直接消费云端结果，不偷偷兜底"""
    monkeypatch.setattr(orch, "_llm_fallback_classify",
                        lambda msg: (_ for _ in ()).throw(
                            AssertionError("disabled 不应本地兜底")))
    intent, source = orch._resolve_intent(
        _req(intent_decision=_decision("general_chat", 0.0, fallback="disabled")),
        LLM_MSG)
    assert source == "cloud_rule" and intent.group == "general_chat"


def test_malformed_decision_full_legacy(orch):
    """畸形/未知 intent/非法字段 → decision_to_intent None → 完整 legacy
    （本地分类；短消息高置信不出兜底 → local）"""
    cases = [
        {},                                            # 空 dict
        "not-a-dict",                                  # 类型不对
        {"v": 2, "intent": "data_task"},               # v 版本不认
        {"v": 1, "intent": "nope"},                    # 未知 intent
        {"v": 1, "intent": "direct"},                  # direct 组不下发
        {"v": 1, "intent": "data_task", "source": "x"},  # 非法 source
        {"v": 1, "intent": "data_task", "fallback": "x"},  # 非法 fallback
        {"v": 1, "intent": "data_task", "confidence": "high"},  # 非数字
        {"v": 1, "intent": "data_task", "confidence": True},  # bool 拒绝
        {"v": 1, "intent": "data_task", "confidence": 1.5},  # 越界
    ]
    for bad in cases:
        intent, source = orch._resolve_intent(_req(intent_decision=bad),
                                              "帮我分析这个数据集")
        assert source == "local", (bad, source)
        assert intent.group == "data_task", bad


def test_rules_version_drift_still_consumes(orch):
    """rules_version 漂移 → 已知 intent 仍消费（前向兼容，消费方 warning）"""
    intent, source = orch._resolve_intent(
        _req(intent_decision=_decision("data_task", 0.5, rules_version=999)),
        "随便说点什么")
    assert source == "cloud_rule" and intent.group == "data_task"


def test_legacy_no_decision_byte_equivalent(orch):
    """旧 payload 无 intent_decision 字段 → legacy 与直接 classifier 逐字节
    等价（黄金样本：计划优先覆盖）"""
    from yuanai_core.pure.intent_router import classifier as intent_clf
    msg = "帮我制定一个计划：先抓取 https://example.com 的页面内容，再做描述性统计分析和图表"
    intent, source = orch._resolve_intent(_req(intent_decision=None), msg)
    expected = intent_clf.classify(msg)
    assert source == "local"
    assert intent.group == expected.group
    assert intent.confidence == expected.confidence
    assert intent.group == "plan_task"


def test_legacy_long_low_conf_local_fallback(orch, monkeypatch):
    """无决策 + 长低置信 → 本地分类 + 本地兜底（local_fallback）"""
    monkeypatch.setattr(orch, "_llm_fallback_classify",
                        lambda msg: IntentMatch("knowledge_q", 0.7))
    intent, source = orch._resolve_intent(_req(intent_decision=None), LLM_MSG)
    assert source == "local_fallback" and intent.group == "knowledge_q"


def test_empty_message_legacy(orch):
    """空消息无决策 → legacy → general_chat"""
    intent, source = orch._resolve_intent(_req(intent_decision=None), "")
    assert source == "local" and intent.group == "general_chat"


# ---------------- _llm_fallback_classify ----------------

def test_llm_fallback_classify_parses_group(orch, monkeypatch):
    from agent import orchestrator as orch_mod

    class _Resp:
        content = "crawl_task"

    class _LLM:
        def invoke(self, messages):
            return _Resp()

    monkeypatch.setattr(orch_mod, "get_llm", lambda *a, **k: _LLM())
    fb = orch._llm_fallback_classify("长消息")
    assert fb is not None
    assert fb.group == "crawl_task" and fb.confidence == 0.7


def test_llm_fallback_classify_failure_none(orch, monkeypatch):
    from agent import orchestrator as orch_mod

    class _Boom:
        def invoke(self, messages):
            raise RuntimeError("llm down")

    monkeypatch.setattr(orch_mod, "get_llm", lambda *a, **k: _Boom())
    assert orch._llm_fallback_classify("长消息") is None


# ==================== T60 C3a（2026-12-10）：文本对话 AI 自主切 CC 链回归锁 ====================

def test_delegate_claude_intent_loads_cc_tool(orch):
    """代码/终端意图 → 本地统筹自动加载 CC 委派工具（装了就直接用）"""
    tools = orch._build_tools_for_intent(IntentMatch("delegate_claude", 0.8))
    assert "delegate_to_claude_agent" in [t.name for t in tools]


def test_general_chat_includes_cc_route(orch):
    """闲聊兜底组含 delegate_all → CC 委派工具在列（AI 可自主判断切 CC）"""
    tools = orch._build_tools_for_intent(IntentMatch("general_chat", 0.0))
    assert "delegate_to_claude_agent" in [t.name for t in tools]


def test_claude_tool_disabled_flag():
    """enable_claude=False → CC 委派工具不下发（托盘开关联动）"""
    o = Orchestrator(enable_claude=False)
    tools = o._build_tools_for_intent(IntentMatch("delegate_claude", 0.8))
    assert "delegate_to_claude_agent" not in [t.name for t in tools]


def test_tool_sender_claude_attribution():
    """委派 CC 的工具事件 sender=claude——主对话里「AI 切到 CC」可见（气泡/音色随 CC）"""
    from agent.orchestrator import _tool_sender
    assert _tool_sender("delegate_to_claude_agent") == "claude"
    assert _tool_sender("delegate_to_analysis_agent") == "analysis"
    assert _tool_sender("create_plan") == "orchestrator"
