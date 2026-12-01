"""
意图路由共享层（T30 P2-10 云边同源单一事实源）——纯 stdlib，禁 import
config/langchain/db（云端 API 与本地 Agent/exe 双向 import，必须零重依赖）。

从 agent/intent_classifier.py 全量迁移：IntentMatch / INTENT_TOOL_GROUPS /
关键词表 / 直接命令正则 / IntentClassifier / LLM 兜底提示词 / 单例，
历史怪癖原样保留（空格归一化致 "start browser" 永不命中、"计划" 优先覆盖、
simple_query 合并、0.4 置信阈值、<20 字跳过 LLM 兜底）。

新增（云端第一跳意图路由）：
- RULES_VERSION / AGENT_FEATURE_CLOUD_INTENT：决策版本号与能力协商 feature
- match_direct / score_intents：模块级入口（评估脚本与云端判定共用）
- parse_llm_group：严格复刻 orchestrator Tier1.5 的组名子串匹配（dict 序）
- make_decision / decision_to_intent：决策 JSON 构造/解析（非法返回 None，
  调用方走 legacy——失败兜底必须让失败可感知）
"""

import re
from typing import List, Optional, Dict, Tuple

# 决策协议版本（cloud→edge chat_request.intent_decision 的 "v" 与 "rules_version"）
RULES_VERSION = 1
# 能力协商 feature：新 exe 在 WS hello 声明后才收到云端决策（旧 exe 零感知零成本）
AGENT_FEATURE_CLOUD_INTENT = "cloud_intent_v1"
# <20 字短消息跳过 LLM 兜底（2026-10-26 提速；共享层保证云边口径一致）
SHORT_MESSAGE_CHARS = 20


class IntentMatch:
    """意图分类结果"""

    def __init__(self, group: str, confidence: float, is_direct: bool = False):
        self.group = group
        self.confidence = confidence  # 0.0 - 1.0
        self.is_direct = is_direct    # True = 跳过 LLM，直接执行工具

    def __repr__(self):
        return f"IntentMatch({self.group}, conf={self.confidence:.2f}, direct={self.is_direct})"


# 意图 → 工具类别映射（融合后：脚本工具 scripts_* 直调；仅 automation/claude 保留 delegate）
INTENT_TOOL_GROUPS: Dict[str, List[str]] = {
    "simple_query":           ["general"],
    "data_task":              ["data", "file", "stats", "general", "scripts_analysis"],
    "crawl_task":             ["crawl", "file", "general", "scripts_collection"],
    "memory_task":            ["memory", "knowledge", "general"],
    "medical_q":              ["medical", "knowledge", "general"],
    "plan_task":              ["plan", "general", "scripts_all"],
    "knowledge_q":            ["knowledge", "general", "crawl"],
    # 联网搜索类实时问题（天气/新闻/最新动态）——crawl 类带上 fetch_url/parse_html，
    # 与 system prompt「搜出链接后抓详情」的引导一致（曾因缺 crawl 组导致模型
    # 调用不存在的工具、DSML 文本泄漏）
    "web_query":              ["general", "crawl"],
    "delegate_automation":    ["general", "delegate_automation"],
    "delegate_claude":        ["general", "delegate_claude"],
    # 2026-10-26 提速：闲聊是最高频意图——原含 plan/knowledge 两组把工具 schema
    # 撑大，DeepSeek 预填充 TTFT 实测 1.6s vs 精简 0.7s。计划/知识库有专属
    # 关键词意图（plan_task/knowledge_q）+ LLM 兜底路由，从闲聊组移除
    "general_chat":           ["general", "memory", "delegate_all"],
}

# 每个意图的中英文关键词
INTENT_KEYWORDS: Dict[str, set] = {
    # 注意：裸符号 + - × ÷ 不进关键词（任何文本里的连字符/加号都会误命中，
    # 如「PD-1 的文献」被分去 calculate）；纯算式由 DIRECT_PATTERNS 正则兜底
    "calculate":             {"计算", "求和", "平均数", "百分比", "sum", "average",
                               "算一下", "等于多少", "多少加多少"},
    "weather":               {"天气", "气温", "温度", "下雨", "台风", "weather",
                               "多少度", "冷不冷", "热不热", "forecast"},
    "time":                  {"时间", "日期", "今天", "明天", "星期", "几点",
                                "几号", "time", "date", "现在"},
    "convert":               {"换算", "单位", "转换", "厘米", "公斤", "千克",
                               "convert", "公里", "英里", "平方", "华氏", "摄氏"},
    "data_task":             {"数据", "数据集", "分析", "统计", "图表", "dataset",
                               "csv", "列", "表格", "预览", "describe", "文件",
                               "有几行", "有几列", "什么类型", "查看数据",
                               # 原 delegate_analysis 关键词并入（复杂分析走脚本工具）
                               "复杂分析", "回归", "rfm", "基因", "客户分群",
                               "流失预测", "分类数据", "生物信息", "相关性",
                               "热力图", "3d散点", "火山图", "roc", "聚类"},
    "crawl_task":            {"爬虫", "爬取", "抓取", "网页", "url", "html",
                               "网址", "crawl", "fetch", "采集", "网站",
                               "打开链接", "获取内容", "解析",
                               # 原 delegate_collection 关键词并入
                               "大量采集", "批量", "自动采集", "数据采集"},
    "medical_q":             {"pubmed", "文献", "医学", "基因表达", "物种",
                               "临床试验", "药物", "临床", "生物医学",
                               "meSH", "mesh"},
    "memory_task":           {"记住", "记忆", "我叫", "我的", "memory", "remember",
                               "别忘了", "保存下来"},
    "plan_task":             {"计划", "规划", "定计划", "制定计划", "制定", "执行计划",
                               "我的计划", "计划进度", "任务清单", "安排一下", "plan"},
    "knowledge_q":           {"知识库", "检索", "搜索", "retrieve", "查找",
                               "相关知识", "知识星球", "星球", "导图", "思维导图",
                               "笔记", "mindmap",
                               # 联网搜索类补充（2026-10-17：模型有 search_web 工具
                               # 但分类器不认得这类问题，掉进 general_chat 或 LLM 兜底）
                               "联网", "搜一下", "上网查", "搜索一下", "帮我搜"},
    "web_query":             {"最新动态", "新闻", "今天有什么", "最近有什么",
                               "查一下", "查资料", "上网", "百度", "谷歌"},
    "delegate_automation":   {"浏览器", "审核", "自动化", "截图", "xiaoyuan",
                               "启动浏览器", "打开网页", "操控", "题目审核",
                               "打开chrome", "start browser"},
    "delegate_claude":       {"claude", "code", "写代码", "改代码", "编程",
                               "终端命令", "命令行", "本地运行", "git", "重构",
                               "修bug", "修复bug", "实现功能", "跑命令",
                               "运行测试", "本地文件", "仓库"},
}

# 直接命令正则（匹配后跳过 LLM）
DIRECT_PATTERNS: List[Tuple[str, str, str]] = [
    # (pattern, tool_name, description)
    # 纯加法
    (r'^[\d\s\.\,，]+[\+＋][\d\s\.\,，]+$', "calculate_sum", "calc"),
    # 纯减法
    (r'^[\d\s\.\,，]+[\-－][\d\s\.\,，]+$', "calculate_sum", "calc"),
    # 纯乘法
    (r'^[\d\s\.\,，]+[\*×][\d\s\.\,，]+$', "calculate_multiply", "calc"),
    # 纯除法
    (r'^[\d\s\.\,，]+[\/÷][\d\s\.\,，]+$', "calculate_divide", "calc"),
    # 今天星期几
    (r'(今天|今天是个?|现在)星期几', "get_weekday", "get_weekday"),
    # 现在几点
    (r'^(现在几点|几点了|当前时间)$', "get_current_time", "get_current_time"),
]

# 旧名别名（兼容存量 import：agent/intent_classifier.py 薄层与历史代码）
_KEYWORDS = INTENT_KEYWORDS
_DIRECT_PATTERNS = DIRECT_PATTERNS


def _normalize(message: str) -> str:
    """统一归一化：去首尾空白 + 去半角/全角空格。

    历史怪癖原样保留：归一化后 "start browser" 变成 "startbrowser"，
    永远匹配不到 delegate_automation 关键词——迁移时不得顺手修复。
    """
    return (message or "").strip().replace(" ", "").replace("　", "")


def match_direct(message: str) -> Optional[IntentMatch]:
    """直接命令匹配（模块级入口，评估脚本/云端判定共用）。"""
    msg = _normalize(message)
    if not msg:
        return None
    for pattern, tool_name, group in DIRECT_PATTERNS:
        if re.match(pattern, msg, re.IGNORECASE):
            return IntentMatch("direct", 1.0, is_direct=True)
    return None


def score_intents(message: str) -> Dict[str, int]:
    """关键词打分：intent → 命中数（仅非零项；与 classify 内部口径一致）。"""
    msg = _normalize(message)
    scores: Dict[str, int] = {}
    for intent, keywords in INTENT_KEYWORDS.items():
        hit = sum(1 for kw in keywords if kw.lower() in msg.lower())
        if hit > 0:
            scores[intent] = hit
    return scores


def parse_llm_group(text: str) -> Optional[str]:
    """严格复刻 orchestrator Tier1.5 的 LLM 回复解析：dict 序组名子串匹配，
    返回第一个出现在回复文本中的组名；无命中返回 None。"""
    fb = (text or "").strip().lower()
    if not fb:
        return None
    for group in INTENT_TOOL_GROUPS:
        if group in fb:
            return group
    return None


class IntentClassifier:
    """零成本意图分类器"""

    def classify(self, message: str) -> IntentMatch:
        """关键词匹配 → IntentMatch。低置信度时 group='general_chat'。"""
        if not message.strip():
            return IntentMatch("general_chat", 0.0)

        # Step 1: 直接命令匹配
        msg = _normalize(message)
        direct = self._match_direct(msg)
        if direct:
            return direct

        # Step 2: 关键词打分
        scores = score_intents(msg)

        if not scores:
            return IntentMatch("general_chat", 0.0)

        # Step 3: 取最高分意图
        best = max(scores, key=scores.get)
        # 计划意图优先：含「计划」且带制定/执行语义时，压过 data/crawl 的关键词高分
        # （实测「制定计划先抓取再统计分析」→ data_task 3 分 > plan_task 2 分，
        #   计划工具未加载，模型把计划写在文字里说 create_plan 未注册）。
        # 直接返回并保底置信度——覆盖后按原 best_score 算会低于 0.4 掉回 general_chat。
        if (best != "plan_task" and "计划" in msg and any(
                k in msg for k in ("制定", "规划", "计划一下", "安排", "拆成",
                                   "执行", "我的计划", "计划进度"))):
            return IntentMatch("plan_task", max(scores.get("plan_task", 0) / max(sum(scores.values()), 1), 0.5))
        best_score = scores[best]
        total = sum(scores.values())
        confidence = best_score / max(total, 1)

        # 合并简单查询
        if best in ("calculate", "weather", "time", "convert") and confidence >= 0.3:
            return IntentMatch("simple_query", confidence)

        if confidence >= 0.4:
            return IntentMatch(best, confidence)

        return IntentMatch("general_chat", confidence)

    def _match_direct(self, msg: str) -> Optional[IntentMatch]:
        """匹配直接命令模式。"""
        for pattern, tool_name, group in DIRECT_PATTERNS:
            if re.match(pattern, msg, re.IGNORECASE):
                return IntentMatch("direct", 1.0, is_direct=True)
        return None

    @staticmethod
    def get_tool_categories(intent: IntentMatch) -> List[str]:
        """获取应加载的工具类别列表。"""
        if intent.is_direct:
            return ["general"]
        return INTENT_TOOL_GROUPS.get(intent.group, ["general"])

    @staticmethod
    def needs_fallback_llm(intent: IntentMatch, message: str = "") -> bool:
        """是否需要降级 LLM 分类。

        2026-10-26 提速：短消息（<20 字）跳过兜底——高频闲聊原本每条都付一次
        额外的模型分类调用（实测「1+1等于几」总链路 3.7s，其中兜底分类 ~2s）；
        短消息要么命中关键词、要么直接 general_chat 足够。长消息保留兜底
        （更可能是数据/采集/搜索类任务，值得精确选工具组）。
        """
        if len((message or "").strip()) < SHORT_MESSAGE_CHARS:
            return False
        return intent.confidence < 0.4 or intent.group == "general_chat"


# 降级 LLM 分类提示词（仅在高置信度失败时使用，无工具调用，token 极省；
# 2026-11-14 中文化——全库提示词统一中文）
LLM_CLASSIFIER_PROMPT = """把这条用户消息归入一个类别。只回复类别名，不要任何解释。

类别：
simple_query - 计算、天气、日期时间、单位换算
data_task - 数据集、统计、分析、预览
crawl_task - 网页抓取、URL 抓取、HTML 解析
web_query - 实时联网搜索：新闻、最新动态、「帮我搜一下…」（用 search_web 工具）
memory_task - 记住/回忆用户个人信息
medical_q - PubMed 文献、临床试验、物种、药物可行性
plan_task - 制定计划、查计划进度、执行计划
knowledge_q - 知识库检索或一般联网搜索
delegate_automation - 浏览器控制、审核、自动化
delegate_claude - 写代码、改代码、终端命令、git、本地文件操作

消息：{message}
类别："""


# 全局单例
classifier = IntentClassifier()


# ---------------- 云端第一跳决策（cloud→edge） ----------------

_VALID_SOURCES = ("rule", "llm")
_VALID_FALLBACKS = ("not_needed", "ok", "failed", "disabled")


def make_decision(intent: IntentMatch, source: str, fallback: str) -> Optional[Dict]:
    """构造意图决策 JSON。任何非法输入返回 None（调用方不下发、走 legacy）。

    契约（chat_request.intent_decision 内部字段，不进浏览器协议/数据库）：
    {"v": 1, "rules_version": RULES_VERSION, "intent", "confidence",
     "source": "rule|llm", "fallback": "not_needed|ok|failed|disabled"}
    """
    if source not in _VALID_SOURCES or fallback not in _VALID_FALLBACKS:
        return None
    group = getattr(intent, "group", "")
    if group == "direct" or group not in INTENT_TOOL_GROUPS:
        return None
    confidence = getattr(intent, "confidence", None)
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return None
    confidence = float(confidence)
    if not 0.0 <= confidence <= 1.0:  # NaN 比较恒 False，顺带拒绝
        return None
    return {
        "v": 1,
        "rules_version": RULES_VERSION,
        "intent": group,
        "confidence": confidence,
        "source": source,
        "fallback": fallback,
    }


def decision_to_intent(decision) -> Optional[IntentMatch]:
    """解析云端意图决策为 IntentMatch。畸形/未知 intent/非法字段返回 None
    （调用方走完整 legacy）。rules_version 不一致不在此拒绝——消费方负责
    warning 后仍消费（已知 intent 总比 legacy 再分类好）。"""
    if not isinstance(decision, dict):
        return None
    if decision.get("v") != 1:
        return None
    group = decision.get("intent")
    if not isinstance(group, str) or group == "direct" or group not in INTENT_TOOL_GROUPS:
        return None
    if decision.get("source") not in _VALID_SOURCES:
        return None
    if decision.get("fallback") not in _VALID_FALLBACKS:
        return None
    confidence = decision.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return None
    confidence = float(confidence)
    if not 0.0 <= confidence <= 1.0:
        return None
    return IntentMatch(group, confidence, is_direct=False)


def needs_fallback_llm(intent: IntentMatch, message: str = "") -> bool:
    """模块级包装（云端判定共用；与 IntentClassifier 静态方法同口径）。"""
    return IntentClassifier.needs_fallback_llm(intent, message)
