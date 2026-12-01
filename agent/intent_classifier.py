"""
意图分类兼容薄层（T30 P2-10 云端统筹核心化）——实现已迁移至共享层
`yuanai_core/pure/intent_router.py`（云边同源单一事实源），本文件仅
re-export 供存量 import 站点使用（orchestrator.py:148/386/395、
test_plan_tools.py:136、test_web_search.py:157/164、exe spec hiddenimports）。

新增代码一律 import yuanai_core.pure.intent_router；本薄层不新增逻辑。
"""
from yuanai_core.pure.intent_router import (  # noqa: F401
    # 迁移的存量名字（身份不变：薄层 re-export 的是同一批对象）
    IntentMatch,
    INTENT_TOOL_GROUPS,
    INTENT_KEYWORDS,
    _KEYWORDS,
    DIRECT_PATTERNS,
    _DIRECT_PATTERNS,
    IntentClassifier,
    LLM_CLASSIFIER_PROMPT,
    classifier,
    # 共享层新增（云端第一跳决策）
    RULES_VERSION,
    AGENT_FEATURE_CLOUD_INTENT,
    SHORT_MESSAGE_CHARS,
    match_direct,
    score_intents,
    parse_llm_group,
    needs_fallback_llm,
    make_decision,
    decision_to_intent,
)
