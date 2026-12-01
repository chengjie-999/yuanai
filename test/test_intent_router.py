"""
意图路由共享层测试（T30 P2-10 Commit 1）：
yuanai_core/pure/intent_router.py 单一事实源 + agent/intent_classifier.py 兼容薄层。

覆盖：黄金样本（11 类意图 + 直接命令，置信度精确断言）/ 0.4 阈值 /
simple_query 合并 / 计划优先回归 / 空格怪癖 / needs_fallback_llm 20 字边界 /
parse_llm_group 全形态 / make_decision + decision_to_intent 合法性 /
薄层身份断言（薄层 re-export 的是同一批对象）。
"""

import math

import pytest

from yuanai_core.pure import intent_router as ir
import agent.intent_classifier as thin


# ---------------- 黄金样本（与迁移前 agent/intent_classifier.py 逐条一致） ----------------

# (message, expected_group, expected_confidence)
GOLDEN = [
    # 直接命令三式
    ("200+300", "direct", 1.0),
    ("今天星期几", "direct", 1.0),
    ("现在几点", "direct", 1.0),
    # 11 类意图
    ("帮我分析这个数据集", "data_task", 1.0),
    ("抓取这个网页的数据", "crawl_task", 2 / 3),
    ("记住我叫张三", "memory_task", 1.0),
    ("帮我查一下 pubmed 文献", "medical_q", 2 / 3),
    # 计划优先覆盖：data_task 3 分 > plan_task 2 分，仍归 plan_task 且置信度保底 0.5
    ("帮我制定一个计划：先抓取 https://example.com 的页面内容，再做描述性统计分析和图表",
     "plan_task", 0.5),
    ("执行我的计划", "plan_task", 2 / 3),
    ("看看计划进度", "plan_task", 1.0),
    ("检索知识库里的笔记", "knowledge_q", 1.0),
    ("帮我搜索最新的 AI 大模型动态", "knowledge_q", 1.0),
    ("今天有什么新闻", "web_query", 2 / 3),
    ("打开浏览器帮我截图", "delegate_automation", 1.0),
    ("帮我写代码修复bug", "delegate_claude", 1.0),
    # simple_query 合并
    ("计算 3 加 5 是多少", "simple_query", 1.0),
    ("今天天气怎么样", "simple_query", 0.5),
    # 闲聊（无关键词命中）
    ("你好", "general_chat", 0.0),
    ("帮我讲一个关于星空的故事好吗", "general_chat", 0.0),
]


@pytest.mark.parametrize("msg,expected_group,expected_conf", GOLDEN)
def test_golden_samples(msg, expected_group, expected_conf):
    """黄金样本：迁移后的共享层与迁移前逐条一致（含置信度）。"""
    m = ir.classifier.classify(msg)
    assert m.group == expected_group
    assert m.confidence == pytest.approx(expected_conf)


def test_empty_message():
    assert ir.classifier.classify("").group == "general_chat"
    assert ir.classifier.classify("   ").group == "general_chat"


# ---------------- 阈值与优先级回归 ----------------

def test_confidence_threshold_040():
    """≥0.4 返回具体意图；<0.4 掉回 general_chat（置信度保留）。"""
    # data_task 1 分 / crawl_task 1 分 → conf 0.5 ≥ 0.4
    assert ir.classifier.classify("数据 抓取").group == "data_task"
    # 三类各 1 分 → conf 1/3 < 0.4
    m = ir.classifier.classify("数据 抓取 记忆")
    assert m.group == "general_chat"
    assert m.confidence == pytest.approx(1 / 3)


def test_simple_query_merge_threshold_030():
    """simple_query 合并需 confidence ≥ 0.3。"""
    # calculate/weather 各 1 分 → conf 0.5 ≥ 0.3 → 合并
    assert ir.classifier.classify("计算 天气").group == "simple_query"
    # 四类各 1 分 → conf 0.25 < 0.3 → 不合并，掉回 general_chat
    m = ir.classifier.classify("计算 天气 时间 换算")
    assert m.group == "general_chat"
    assert m.confidence == pytest.approx(0.25)
    # best 不是简单查询类（data_task 3 分压过 calculate 1 分）→ 不合并
    assert ir.classifier.classify("计算这个数据集的统计").group == "data_task"


def test_plan_priority_regression():
    """回归：制定/执行/进度语义压过 data/crawl 关键词高分（计划工具必须加载）。"""
    for msg in [
        '帮我制定一个计划：先抓取 https://example.com 的页面内容，再做描述性统计分析和图表',
        '执行我的计划', '看看计划进度',
    ]:
        assert ir.classifier.classify(msg).group == 'plan_task', msg
    # 不带计划语义的请求不受影响
    assert ir.classifier.classify('帮我分析这个数据集').group == 'data_task'
    assert ir.classifier.classify('抓取这个网页的数据').group == 'crawl_task'
    assert ir.classifier.classify('你好').group == 'general_chat'


def test_start_browser_space_quirk_preserved():
    """历史怪癖原样保留：归一化去空格后 "start browser" 永远匹配不到关键词。"""
    m = ir.classifier.classify("start browser")
    assert m.group != "delegate_automation"
    assert m.group == "general_chat"
    # 关键词表里仍在（两侧怪癖都锁死，迁移不得顺手修复）
    assert "start browser" in ir.INTENT_KEYWORDS["delegate_automation"]


# ---------------- 模块级入口：match_direct / score_intents ----------------

def test_match_direct_module_level():
    """match_direct：模块级直接命令匹配（评估脚本/云端判定共用）。"""
    m = ir.match_direct(" 200 + 300 ")
    assert m is not None and m.is_direct and m.confidence == 1.0
    assert ir.match_direct("今天星期几") is not None
    assert ir.match_direct("今天是个星期几") is not None
    assert ir.match_direct("现在几点") is not None
    assert ir.match_direct("10/2") is not None
    assert ir.match_direct("你好") is None
    assert ir.match_direct("") is None
    assert ir.match_direct(None) is None


def test_score_intents():
    """score_intents：关键词打分口径与 classify 内部一致。"""
    assert ir.score_intents("帮我分析这个数据集") == {"data_task": 3}
    assert ir.score_intents("你好") == {}
    assert ir.score_intents("200+300") == {}
    assert ir.score_intents(None) == {}


# ---------------- needs_fallback_llm 边界（20 字门槛，云边共享口径） ----------------

def test_needs_fallback_llm_short_message_policy():
    """<20 字跳过兜底（2026-10-26 提速口径）。"""
    assert not ir.needs_fallback_llm(ir.IntentMatch("general_chat", 0.0), "你好")
    assert not ir.needs_fallback_llm(ir.IntentMatch("general_chat", 0.0), "字" * 19)
    assert ir.needs_fallback_llm(ir.IntentMatch("general_chat", 0.0), "字" * 20)


def test_needs_fallback_llm_long_message():
    """≥20 字：general_chat 或 confidence<0.4 需要兜底。"""
    long_msg = "字" * 20
    assert ir.needs_fallback_llm(ir.IntentMatch("general_chat", 0.9), long_msg)
    assert ir.needs_fallback_llm(ir.IntentMatch("crawl_task", 0.3), long_msg)
    assert not ir.needs_fallback_llm(ir.IntentMatch("data_task", 0.9), long_msg)
    # 模块级包装与静态方法同口径
    assert ir.needs_fallback_llm(ir.IntentMatch("general_chat", 0.0), long_msg) \
        == ir.classifier.needs_fallback_llm(ir.IntentMatch("general_chat", 0.0), long_msg)


# ---------------- parse_llm_group（严格复刻 Tier1.5 dict 序子串匹配） ----------------

def test_parse_llm_group_basic():
    assert ir.parse_llm_group("data_task") == "data_task"
    assert ir.parse_llm_group("The category is data_task.") == "data_task"
    assert ir.parse_llm_group("DATA_TASK") == "data_task"
    assert ir.parse_llm_group("类别：knowledge_q") == "knowledge_q"
    assert ir.parse_llm_group("some memory_task text") == "memory_task"


def test_parse_llm_group_dict_order():
    """多组名同时出现时按 INTENT_TOOL_GROUPS dict 序取第一个（与 Tier1.5 一致）。"""
    # knowledge_q 在 dict 中先于 general_chat
    assert ir.parse_llm_group("general_chat knowledge_q") == "knowledge_q"
    # data_task 在 dict 中先于 crawl_task
    assert ir.parse_llm_group("crawl_task data_task") == "data_task"


def test_parse_llm_group_no_match():
    assert ir.parse_llm_group("random text") is None
    assert ir.parse_llm_group("") is None
    assert ir.parse_llm_group(None) is None


# ---------------- make_decision / decision_to_intent（云端第一跳决策契约） ----------------

def test_make_decision_valid():
    d = ir.make_decision(ir.IntentMatch("data_task", 0.9), "rule", "not_needed")
    assert d == {"v": 1, "rules_version": 1, "intent": "data_task",
                 "confidence": 0.9, "source": "rule", "fallback": "not_needed"}
    d2 = ir.make_decision(ir.IntentMatch("web_query", 0.7), "llm", "ok")
    assert d2["source"] == "llm" and d2["fallback"] == "ok"
    assert d2["rules_version"] == ir.RULES_VERSION


def test_make_decision_invalid_returns_none():
    m = ir.IntentMatch("data_task", 0.9)
    assert ir.make_decision(m, "bogus", "not_needed") is None
    assert ir.make_decision(m, "rule", "bogus") is None
    assert ir.make_decision(ir.IntentMatch("direct", 1.0, is_direct=True),
                            "rule", "not_needed") is None
    assert ir.make_decision(ir.IntentMatch("unknown_group", 0.9), "rule", "not_needed") is None
    assert ir.make_decision(ir.IntentMatch("data_task", 1.5), "rule", "not_needed") is None
    assert ir.make_decision(ir.IntentMatch("data_task", -0.1), "rule", "not_needed") is None
    assert ir.make_decision(ir.IntentMatch("data_task", float("nan")), "rule", "not_needed") is None
    assert ir.make_decision(ir.IntentMatch("data_task", True), "rule", "not_needed") is None
    assert ir.make_decision(ir.IntentMatch("data_task", "high"), "rule", "not_needed") is None
    assert ir.make_decision(ir.IntentMatch("data_task", None), "rule", "not_needed") is None
    assert ir.make_decision(object(), "rule", "not_needed") is None


def test_decision_to_intent_roundtrip():
    d = ir.make_decision(ir.IntentMatch("plan_task", 0.5), "rule", "not_needed")
    m = ir.decision_to_intent(d)
    assert m is not None
    assert m.group == "plan_task"
    assert m.confidence == 0.5
    assert not m.is_direct


def test_decision_to_intent_malformed():
    assert ir.decision_to_intent(None) is None
    assert ir.decision_to_intent("str") is None
    assert ir.decision_to_intent([]) is None
    assert ir.decision_to_intent({"v": 2, "intent": "data_task"}) is None
    assert ir.decision_to_intent({"intent": "data_task"}) is None  # 缺 v
    assert ir.decision_to_intent({"v": 1, "intent": "unknown"}) is None
    assert ir.decision_to_intent({"v": 1, "intent": "direct"}) is None
    assert ir.decision_to_intent({"v": 1, "intent": 123}) is None


def test_decision_to_intent_invalid_fields():
    base = {"v": 1, "rules_version": 1, "intent": "data_task",
            "confidence": 0.9, "source": "rule", "fallback": "not_needed"}
    assert ir.decision_to_intent({**base, "source": "bogus"}) is None
    assert ir.decision_to_intent({**base, "fallback": "bogus"}) is None
    assert ir.decision_to_intent({**base, "confidence": "0.9"}) is None
    assert ir.decision_to_intent({**base, "confidence": True}) is None
    assert ir.decision_to_intent({**base, "confidence": 1.5}) is None
    assert ir.decision_to_intent({**base, "confidence": float("nan")}) is None
    assert ir.decision_to_intent({k: v for k, v in base.items() if k != "confidence"}) is None


def test_decision_to_intent_confidence_int_ok():
    """confidence 整数是合法值（JSON 数字）。"""
    m = ir.decision_to_intent({"v": 1, "intent": "data_task", "confidence": 1,
                               "source": "rule", "fallback": "not_needed"})
    assert m is not None and m.confidence == 1.0


def test_decision_to_intent_rules_version_lenient():
    """rules_version 不一致/缺失不在此拒绝——消费方 warning 后仍消费。"""
    base = {"v": 1, "rules_version": 1, "intent": "data_task",
            "confidence": 0.9, "source": "rule", "fallback": "not_needed"}
    assert ir.decision_to_intent({**base, "rules_version": 2}) is not None
    assert ir.decision_to_intent({k: v for k, v in base.items() if k != "rules_version"}) is not None


# ---------------- 兼容薄层身份断言（agent.intent_classifier 是同一批对象） ----------------

def test_thin_layer_identity():
    """薄层 re-export 的是共享层的同一批对象（存量 import 站点零行为变化）。"""
    assert thin.classifier is ir.classifier
    assert thin.IntentClassifier is ir.IntentClassifier
    assert thin.IntentMatch is ir.IntentMatch
    assert thin.INTENT_TOOL_GROUPS is ir.INTENT_TOOL_GROUPS
    assert thin.INTENT_KEYWORDS is ir.INTENT_KEYWORDS
    assert thin._KEYWORDS is ir.INTENT_KEYWORDS
    assert thin.DIRECT_PATTERNS is ir.DIRECT_PATTERNS
    assert thin._DIRECT_PATTERNS is ir.DIRECT_PATTERNS
    assert thin.LLM_CLASSIFIER_PROMPT == ir.LLM_CLASSIFIER_PROMPT
    assert thin.RULES_VERSION == ir.RULES_VERSION == 1
    assert thin.AGENT_FEATURE_CLOUD_INTENT == ir.AGENT_FEATURE_CLOUD_INTENT == "cloud_intent_v1"


def test_thin_layer_behavior_identical():
    """薄层 classify 与共享层逐条一致（黄金样本双跑）。"""
    for msg, expected_group, _ in GOLDEN:
        assert thin.classifier.classify(msg).group == expected_group, msg
