import os
import sys
from dotenv import load_dotenv

# 安装包化（2026-10-16）：exe 模式 .env 从数据根读取
# （%LOCALAPPDATA%\XiaoYuanAI\.env，与 data 同处统一管理，不散落 exe 旁）；
# 源码/云端模式维持 cwd/.env（服务器工作目录）不变
if getattr(sys, "frozen", False):
    from utils.data_path import frozen_data_root
    load_dotenv(os.path.join(frozen_data_root(), ".env"))
else:
    load_dotenv()

# ===================== 模型配置 =====================

import json as _json
from pathlib import Path as _Path

# 2026-10-16 模型换代：
# - 豆包 Seed 2.1 已上线（pro 260628 / lite 260915）但账号尚未在方舟控制台开通
#   （ModelNotOpen）→ 暂回退 2.0，开通后把 _DOUBAO_* 换成 2.1 并在
#   yuanai_core/pure/model_upgrades.py 重新登记升级映射
# - DeepSeek V4 Flash 已退役（官方路由至 V4.1 Flash，新 ID = deepseek-flash）；
#   V4 Pro 0813 仍在服务
_DOUBAO_PRO = "doubao-seed-2-0-pro-260215"
_DOUBAO_LITE = "doubao-seed-2-0-lite-260215"
_DEEPSEEK_FLASH = "deepseek-flash"
_DEEPSEEK_PRO = "deepseek-v4-pro"

_DEFAULT_MODELS = {
    _DOUBAO_PRO: {"label": "豆包 Pro", "provider": "Doubao"},
    _DOUBAO_LITE: {"label": "豆包 Lite", "provider": "Doubao"},
    _DEEPSEEK_FLASH: {"label": "DeepSeek V4.1 Flash", "provider": "DeepSeek"},
    _DEEPSEEK_PRO: {"label": "DeepSeek V4 Pro", "provider": "DeepSeek"},
}

def _load_models() -> dict:
    models = dict(_DEFAULT_MODELS)
    try:
        from utils.data_path import root_path as _root_path
        custom_path = _Path(_root_path()) / "data" / "models.json"
        if custom_path.exists():
            with open(custom_path, "r", encoding="utf-8") as f:
                custom = _json.load(f)
            if isinstance(custom, dict):
                # 2026-11-14 修复：models.json 顶层混着 _agent_models/_system_config/
                # _smtp 等配置键——此前全量 update 把它们当模型合并进 MODELS，
                # 前端模型下拉出现 "_agent_models"/"custom" 之类垃圾条目
                for k, v in custom.items():
                    if not k.startswith("_") and isinstance(v, dict) and v.get("label"):
                        models[k] = v
    except Exception:
        pass
    return models

MODELS = _load_models()

MODEL_NAMES = list(MODELS.keys())
DEFAULT_MODEL = _DEEPSEEK_FLASH
VISION_MODEL = _DOUBAO_PRO  # DeepSeek 不支持图片，识图自动切豆包
DEFAULT_TEMPERATURE = 0.7

# ===================== 后台设定中心（2026-10-17） =====================
# 存储：models.json 的 `_system_config` 键（与 _agent_models/_voice_config 同构，
# models_file 单点读写原子落盘）。选择链：env 优先（保持生产语义）→
# _system_config → 代码默认。GET /admin/system-config 返回 env_override 标记，
# UI 对 env 压住的项显示黄色提示「环境变量已设置，优先级高于后台」。

_DEFAULT_SYSTEM_CONFIG = {
    # 记忆机制（MEMORY_* 12 项）
    "memory_enabled": True,
    "memory_working_window": 20,
    "memory_trigger_chars": 8000,
    "memory_fold_min_messages": 5,
    "memory_fold_min_chars": 800,
    "memory_fold_input_max_chars": 12000,
    "memory_max_items": 100,
    "memory_max_chars": 2000,
    "memory_fold_timeout_s": 120,
    "memory_fold_daily_max": 50,
    "memory_organize_delete_daily_max": 3,
    # 对话沉淀候选区（T6-P1，2026-11-21；T32 频率整改：阈值提高+每日上限收紧）
    "candidate_enabled": True,
    "candidate_trigger_msgs": 8,
    "candidate_trigger_chars": 1600,
    "candidate_input_max_chars": 8000,
    "candidate_daily_max": 2,
    "candidate_timeout_s": 120,
    # 笔记 AI 字段（知识星球 P2，2026-11-21）：摘要/标签自动填充 + 源变检测
    "note_fields_enabled": True,
    "note_fields_daily_max": 20,
    "note_fields_timeout_s": 90,
    # 推理强度（DeepSeek 系列；low/medium/high）
    "reasoning_effort": "low",
    # 成本护栏
    # 公开注册（2026-10-30 开放：默认开，后台「系统参数」可关；防刷限流兜底）
    "register_open": True,
    "daily_message_quota": 50,
    # T23-P0（2026-11-22）：用户 Agent LLM 云端代理每用户每日调用配额（0 = 不限）
    "agent_llm_daily_limit": 300,
    "voice_enabled": True,
    # 用户侧成本展示的盈利系数（2026-10-30）：计费价 = 实际成本 × 系数；
    # 后台「设置 → 系统参数」可改，热更新生效
    "cost_profit_multiplier": 1.8,
    # 欠费限制门槛（2026-10-30 用户拍板；2026-11-06 改默认 11）：显示金额
    # ≤ -门槛 时限制聊天使用；后台「设置 → 系统参数」可改（0 = 不限制）
    "arrears_limit": 11,
    # 新用户赠送体验额度（盈利 MVP 2026-11-06）：注册成功自动记一笔 confirmed 收款
    "gift_amount": 5,
    # 模型定价（dict，空=用内置默认；合并 MODEL_PRICING）
    "model_pricing": {},
    # 助手设定（提示词，模型自知的「可编辑设定」）
    "chat_system_prompt": "",
    "self_report_template": ("你当前实际运行的模型 ID 是 {model}。"
                             "当用户问「你是什么模型/哪个模型」时，如实回答这个模型 ID，"
                             "不要模糊、不要编造其他名称。"),
    # 默认能力说明（模型自知的另一半：「知道自己能干啥不能干啥」；
    # 后台「设置 → 助手设定」可改）。曾出现模型被要「打开计划页面」时回答
    # 「给不了/没权限」——其实它调用一次计划工具入口就会出现。
    "capability_note": ("界面入口说明（重要）：计划面板、分析看板等界面由客户端提供，"
                        "而你**有能力让入口出现**——你调用计划相关工具（create_plan/"
                        "execute_plan/get_plan_status）后，你回复的气泡会自动带上"
                        "「打开面板」按钮，用户点击即进入计划面板。用户要打开计划面板时，"
                        "直接调用一次 get_plan_status（顺便报进度），按钮就会出现——"
                        "不要说「无法给链接」「没有能力生成入口」。"
                        "计划有执行中/排队中任务时聊天页顶部有「后台执行中」指示条；"
                        "分析完成后你的气泡同样自动带看板的「打开面板」按钮。"
                        "不要编造不存在的标签页或路径；用户设置等其余界面在页面右上角。"
                        "定制服务（盈利方向）：用户咨询内容审核、数据分析、生物信息、量化"
                        "等领域定制服务时，说明平台提供该方向专业服务（交付走分析/检索/审核"
                        "工具），可引导用户通过充值中心或微信 17852428208 联系详谈。"),
}

# 键 → env 名（env 优先链；不在映射的键只走 _system_config）
_SYS_CONFIG_ENV_MAP = {
    "memory_enabled": "MEMORY_ENABLED",
    "memory_working_window": "MEMORY_WORKING_WINDOW",
    "memory_trigger_chars": "MEMORY_TRIGGER_CHARS",
    "memory_fold_min_messages": "MEMORY_FOLD_MIN_MESSAGES",
    "memory_fold_min_chars": "MEMORY_FOLD_MIN_CHARS",
    "memory_fold_input_max_chars": "MEMORY_FOLD_INPUT_MAX_CHARS",
    "memory_max_items": "MEMORY_MAX_ITEMS",
    "memory_max_chars": "MEMORY_MAX_CHARS",
    "memory_fold_timeout_s": "MEMORY_FOLD_TIMEOUT_S",
    "memory_fold_daily_max": "MEMORY_FOLD_DAILY_MAX",
    "memory_organize_delete_daily_max": "MEMORY_ORGANIZE_DELETE_DAILY_MAX",
    "reasoning_effort": "REASONING_EFFORT",
    "register_open": "REGISTER_OPEN",
    "daily_message_quota": "DAILY_MESSAGE_QUOTA",
    "agent_llm_daily_limit": "AGENT_LLM_DAILY_LIMIT",
    "voice_enabled": "VOICE_ENABLED",
    "cost_profit_multiplier": "COST_PROFIT_MULTIPLIER",
    "arrears_limit": "ARREARS_LIMIT",
    "gift_amount": "GIFT_AMOUNT",
    # 对话沉淀候选区（T6-P1，2026-11-21）
    "candidate_enabled": "CANDIDATE_ENABLED",
    "candidate_trigger_msgs": "CANDIDATE_TRIGGER_MSGS",
    "candidate_trigger_chars": "CANDIDATE_TRIGGER_CHARS",
    "candidate_input_max_chars": "CANDIDATE_INPUT_MAX_CHARS",
    "candidate_daily_max": "CANDIDATE_DAILY_MAX",
    "candidate_timeout_s": "CANDIDATE_TIMEOUT_S",
    # 笔记 AI 字段（知识星球 P2，2026-11-21）
    "note_fields_enabled": "NOTE_FIELDS_ENABLED",
    "note_fields_daily_max": "NOTE_FIELDS_DAILY_MAX",
    "note_fields_timeout_s": "NOTE_FIELDS_TIMEOUT_S",
}


def _load_system_config() -> dict:
    result = dict(_DEFAULT_SYSTEM_CONFIG)
    try:
        from utils.data_path import root_path as _root_path
        custom_path = _Path(_root_path()) / "data" / "models.json"
        if custom_path.exists():
            with open(custom_path, "r", encoding="utf-8") as f:
                data = _json.load(f)
            if isinstance(data, dict):
                custom = data.get("_system_config", {})
                if isinstance(custom, dict):
                    result.update(custom)
    except Exception:
        pass
    return result


SYSTEM_CONFIG = _load_system_config()


def env_overrides_system_config(key: str) -> bool:
    """该键是否被环境变量压住（后台 UI 提示用）"""
    env_key = _SYS_CONFIG_ENV_MAP.get(key)
    return bool(env_key and os.getenv(env_key) is not None)


def _syscfg(key: str):
    """env 优先 → _system_config → 默认（返回原始类型）"""
    env_key = _SYS_CONFIG_ENV_MAP.get(key)
    if env_key:
        raw = os.getenv(env_key)
        if raw is not None:
            default = _DEFAULT_SYSTEM_CONFIG[key]
            if isinstance(default, bool):
                return raw.lower() == "true"
            if isinstance(default, int):
                try:
                    return int(raw)
                except ValueError:
                    return default
            return raw
    return SYSTEM_CONFIG.get(key, _DEFAULT_SYSTEM_CONFIG[key])


# 助手设定（模型自知的提示词，后台可编辑）
SELF_REPORT_TEMPLATE = str(_syscfg("self_report_template"))

# C8（2026-10-29）：服务端 canonical 人设默认值——此前默认空串时 /stream 用
# 客户端提交的 system_prompt（客户端可覆盖平台人设/安全指令，审计第 13 条）。
# 现与前端 SYSTEM_PROMPT_BASE 同文（前端 GET /chat/system-prompt 同源读取），
# 后台「设置 → 助手设定」仍可覆盖；单一事实源 = 服务端。
DEFAULT_CHAT_SYSTEM_PROMPT = '你是小元AI的统筹助手。数据分析、数据采集、生命科学等能力以「脚本工具」（script_ 开头）直接挂在你名下，一次函数调用即可选定脚本并执行，不需要委派。\n\n## 工具\n- 脚本工具：script_descriptive_stats（描述性统计）/ script_correlation（相关性）/ script_regression（回归）/ script_categorical（分类数据）/ script_timeseries（时间序列）/ script_preprocess（数据预处理）/ script_rfm_cluster（RFM 分群）/ script_churn_predict（流失预测）/ script_gene_expression（基因表达）/ script_generic_crawl（通用网页采集）\n- create_plan：多步组合任务先拆草稿计划（每步写清 skill 与意图，能确定脚本时填 script 工具名与 params，信息不足先问用户）；execute_plan：用户说「执行」时把计划加入队列；get_plan_status：查询进度\n- search_web：联网搜索（query 核心短语分词；摘要通常已足够回答，仅需正文详情时才用 fetch_url + parse_html）\n- retrieve_planet_knowledge：检索用户个人知识星球（导图/笔记，只读）\n- get_element_data：查询化学元素数据（符号/英文名/中文名，留空返回 118 元素索引）；回答中引用具体元素时用 [中文名](element:符号) 标注（如 [锂](element:Li)），前端渲染为可点击元素芯片\n- run_ecosim：运行生态模型小规模模拟（model=lv Lotka-Volterra 方程 / wolf-sheep 狼羊草空间模拟；params_json 传 JSON 参数串如 {"wolves0":60,"max_steps":150}，上限 200 步）；回答给出关键数字与结论，完整动画与数据集引导用户去模拟页 /chat/agent/eco\n- delegate_to_automation_agent：仅浏览器控制/审核等需多步自主操作的任务\n\n## 计划流\n多步骤组合任务（如「先抓取数据，再做统计分析」）先用 create_plan 制定草稿计划并向用户复述步骤，说明「说『执行』才会开始」；用户明确说执行时再调用 execute_plan。不要用文字代替计划、不要连续自行委派执行。\n\n## 群聊说话人协议\n历史消息中带【xx Agent】前缀的是其他智能体说过的话，不是你说的；无前缀的 assistant 消息才是你自己说过的。不要复述、冒充或接续别人的话，不要替其他智能体总结其发言。\n\n## 工作原则\n1. 判断意图：分析/采集类直接选脚本工具执行，一句话说明在做什么\n2. 工具返回结果清晰完整时，只做简短确认如“以上是结果”，不要再复述；需要解读、比较或给出建议时才补充分析\n3. 每段回答的结尾必须使用句号等完整标点收尾，不要戛然而止（用户会误以为回复被截断）\n4. 对话结束或任务完成时，用自然语言简短总结本次完成了什么、关键结论是什么（几句话要点即可）\n5. 表达风格用户友好：技术内容多给代码示例；数据对比、统计结果必须用图表直观表达（` ```html` 交互页面 / ` ```svg` 图形 / ` ```mermaid` 图表；脚本工具产出的 plotly 看板客户端自动渲染并附「打开面板」入口）——不要输出 markdown 表格堆数字\n6. 写 HTML 页面时，页面底部必须带小元AI 入口条：固定底栏、品牌蓝渐变底白字（linear-gradient(135deg,#3b82f6,#2563eb)）、文案「由 小元AI 生成 · 打开官网」链接 https://cjyuanai.cn（target=_blank）、页面内容底部留 44px 空间'

CHAT_SYSTEM_PROMPT = str(_syscfg("chat_system_prompt")) or DEFAULT_CHAT_SYSTEM_PROMPT
CAPABILITY_NOTE = str(_syscfg("capability_note"))


def self_report_text(model: str) -> str:
    """自报注入文案（运行时真值填充模型 ID，不可被编辑成假值）"""
    try:
        return SELF_REPORT_TEMPLATE.format(model=model)
    except Exception:
        return f"你当前实际运行的模型 ID 是 {model}。"


# 推理强度（DeepSeek 系列 reasoning_effort，.env/后台可覆盖）：
#   low = 快答省 token（默认）；medium = 标准；high = 深度思考（复杂分析）
# 豆包系列不走此参数——思考模式由方舟接入点（火山控制台 endpoint）的 thinking 开关控制
REASONING_EFFORT = str(_syscfg("reasoning_effort"))

# 模型 API 定价（元 / 百万 token，成本面板用）。
# ⚠ 价格为占位默认值，以官方最新价为准；整体覆盖：.env 设 MODEL_PRICING_JSON
#   形如 {"deepseek-v4-pro": {"in": 2.0, "out": 8.0}, ...}；未列出的模型记 0 成本（标记未定价）
_MODEL_PRICING_DEFAULTS = {
    _DEEPSEEK_FLASH: {"in": 0.5, "out": 2.0},   # V4.1 Flash（占位，沿用 V4 Flash 价，以官方为准）
    _DEEPSEEK_PRO: {"in": 2.0, "out": 8.0},
    _DOUBAO_LITE: {"in": 0.3, "out": 0.6},      # Seed 2.1 占位价，以官方为准
    _DOUBAO_PRO: {"in": 0.8, "out": 2.0},
    # 按次计费（非 token 计价）：DeepSeek 官方搜索 5 元/千次成功（2026-11-01 免费期后生效）
    "deepseek-search": {"per_call": 0.005},
}
MODEL_PRICING = _MODEL_PRICING_DEFAULTS
try:
    _pricing_env = os.getenv("MODEL_PRICING_JSON", "")
    if _pricing_env:
        _pricing_custom = json.loads(_pricing_env)
        if isinstance(_pricing_custom, dict):
            MODEL_PRICING = {**_MODEL_PRICING_DEFAULTS, **_pricing_custom}
except Exception:
    pass
# 后台设定中心的 model_pricing 合并（env MODEL_PRICING_JSON 仍优先）
_pricing_syscfg = _syscfg("model_pricing")
if isinstance(_pricing_syscfg, dict) and _pricing_syscfg:
    MODEL_PRICING = {**MODEL_PRICING, **_pricing_syscfg}

# Agent 模型分配 — 统一入口，消除代码中 15+ 处硬编码。
# 模型淘汰可更换（2026-10-16）：后台「模型配置」页可编辑分配（存 models.json
# _agent_models，PUT /admin/agent-models 热更新 reload_agent_models）
_DEFAULT_AGENT_MODEL_MAP = {
    # 通用快模型 — 意图识别 / 任务路由 / 简单爬取
    "orchestrator": _DEEPSEEK_FLASH,
    "collection": _DEEPSEEK_FLASH,
    # 强推理 — 数据分析 / 复杂统计 / 图表生成
    "analysis": _DEEPSEEK_PRO,
    # 多模态 — 浏览器截图 / 视觉审核 / 图片理解
    "automation": _DOUBAO_PRO,
    "audit": _DOUBAO_PRO,
    # 辅助任务 — 记忆折叠 / 星球文章化（后台可换，env 仍优先）
    "memory_fold": _DOUBAO_LITE,
    "planet_article": _DOUBAO_LITE,
}


def _load_agent_models() -> dict:
    """从 models.json 读取自定义 Agent 模型分配，合并到默认映射"""
    result = dict(_DEFAULT_AGENT_MODEL_MAP)
    try:
        from utils.data_path import root_path as _root_path
        custom_path = _Path(_root_path()) / "data" / "models.json"
        if custom_path.exists():
            with open(custom_path, "r", encoding="utf-8") as f:
                data = _json.load(f)
            if isinstance(data, dict):
                custom = data.get("_agent_models", {})
                if isinstance(custom, dict):
                    result.update(custom)
    except Exception:
        pass
    return result


AGENT_MODEL_MAP = _load_agent_models()

# Agent 角色（用户可感知的执行体）；memory_fold/planet_article 是辅助任务，
# 在分配表里可换但不作为「角色」对外（auth 端点 valid_roles 用本表）
AGENT_ROLE_KEYS = ("orchestrator", "collection", "analysis", "automation", "audit")


def _model_with_override(env_key: str, map_key: str, default: str) -> str:
    """模型选择链：env 优先 → models.json 分配覆盖 → 代码默认"""
    return os.getenv(env_key) or AGENT_MODEL_MAP.get(map_key) or default


# 知识星球「导图 → 文章化笔记」转换模型（注意：必须显式传模型名，call_llm 默认名会炸）
# 2026-10-31 统一默认 deepseek-flash（与主模型一致）；后台可换（分配键 planet_article）。
PLANET_ARTICLE_MODEL = _model_with_override(
    "PLANET_ARTICLE_MODEL", "planet_article", "deepseek-flash")


def reload_agent_models() -> None:
    """后台模型分配改动后热更新：AGENT_MODEL_MAP 原地替换（所有引用方生效），
    派生字符串重算（使用处均为函数内惰性 import，取模块属性即时生效）"""
    global MEMORY_MODEL, PLANET_ARTICLE_MODEL
    AGENT_MODEL_MAP.clear()
    AGENT_MODEL_MAP.update(_load_agent_models())
    MEMORY_MODEL = _model_with_override("MEMORY_MODEL", "memory_fold", "deepseek-flash")
    PLANET_ARTICLE_MODEL = _model_with_override(
        "PLANET_ARTICLE_MODEL", "planet_article", "deepseek-flash")


# ==================== 分析技能包计费（0037，2026-11-19 盈利第一批；订阅档 0039） ====================
# 存储：models.json `_billing` 键（GET/PUT /admin/billing 热更新
# reload_script_billing；env 兜底 SCRIPT_BILLING_*）。原则：免费额度
# 「刚好不够用」、按次定价、绝不给无限量。
# 订阅档（0039，方案 plans/monetization-2026-11.md 第二步「订阅+用量混合」）：
# active 订阅优先消耗额度（included_calls 内免费），超额/过期回落按次。
_DEFAULT_SUBSCRIPTION_TIERS = [
    {"key": "pro_month", "name": "专业月卡", "price": 29, "included_calls": 60, "duration_days": 30},
    {"key": "biz_month", "name": "企业月卡", "price": 199, "included_calls": 600, "duration_days": 30},
]
_DEFAULT_SCRIPT_BILLING = {"enabled": True, "free_quota": 2, "price": 9.9,
                           "subscriptions": _DEFAULT_SUBSCRIPTION_TIERS}


def _load_script_billing() -> dict:
    """env 优先 → models.json _billing → 默认（enabled/free_quota/price/subscriptions）"""
    result = dict(_DEFAULT_SCRIPT_BILLING)
    result["subscriptions"] = [dict(t) for t in _DEFAULT_SUBSCRIPTION_TIERS]
    try:
        result["enabled"] = os.getenv("SCRIPT_BILLING_ENABLED", "1") == "1"
        result["free_quota"] = int(os.getenv("SCRIPT_FREE_QUOTA", result["free_quota"]))
        result["price"] = float(os.getenv("SCRIPT_PRICE", result["price"]))
    except Exception:
        pass
    try:
        from utils.data_path import root_path as _root_path
        custom_path = _Path(_root_path()) / "data" / "models.json"
        if custom_path.exists():
            with open(custom_path, "r", encoding="utf-8") as f:
                data = _json.load(f)
            if isinstance(data, dict):
                custom = data.get("_billing", {})
                if isinstance(custom, dict):
                    if "enabled" in custom:
                        result["enabled"] = bool(custom["enabled"])
                    if "free_quota" in custom:
                        result["free_quota"] = int(custom["free_quota"])
                    if "price" in custom:
                        result["price"] = float(custom["price"])
                    if "subscriptions" in custom:
                        tiers = []
                        for t in custom["subscriptions"]:
                            if isinstance(t, dict) and t.get("key"):
                                tiers.append({
                                    "key": str(t["key"])[:32],
                                    "name": str(t.get("name", t["key"]))[:64],
                                    "price": round(float(t.get("price", 0)), 2),
                                    "included_calls": int(t.get("included_calls", 0)),
                                    "duration_days": int(t.get("duration_days", 30)),
                                })
                        if tiers:
                            result["subscriptions"] = tiers
    except Exception:
        pass
    return result


SCRIPT_BILLING = _load_script_billing()


def reload_script_billing() -> None:
    """后台计费配置改动后热更新（原地替换，引用方取模块属性即时生效）"""
    SCRIPT_BILLING.clear()
    SCRIPT_BILLING.update(_load_script_billing())


def subscription_tiers() -> list:
    """订阅档位清单（热配置实时读；异常回落默认档）"""
    tiers = SCRIPT_BILLING.get("subscriptions")
    if not isinstance(tiers, list) or not tiers:
        return [dict(t) for t in _DEFAULT_SUBSCRIPTION_TIERS]
    return [dict(t) for t in tiers]

# ===================== 记忆机制（短期工作记忆 / 长期条目化记忆） =====================
# 决策：最近 N 条原样保留；超出部分豆包 lite 后台异步折叠成条目化事实存 users.memory；
# 设置页「我的记忆」透明可编辑；点踩内容不进记忆。选择链：env 优先 → 后台设定中心
# （_system_config）→ 默认；后台改完 reload_system_config 热更新。
MEMORY_ENABLED = bool(_syscfg("memory_enabled"))                          # 压缩总开关
MEMORY_MODEL = _model_with_override("MEMORY_MODEL", "memory_fold", "deepseek-flash")  # 折叠用模型（2026-10-31 统一主模型系，豆包仅多模态/审核场景）
# 对话昵称生成模型（2026-10-31 用户拍板：直接用 deepseek-flash，不用豆包——本地豆包端点不通生成失败）
TITLE_MODEL = _model_with_override("TITLE_MODEL", "title_gen", "deepseek-flash")

# 追问预测（2026-10-31 用户拍板）：一轮对话完成后 AI 预测用户接下来可能问的问题
# （普通/娱乐对话生效；coding 桥接与自动化工具轮次不出现）
FOLLOWUP_SUGGEST_ENABLED = os.getenv("FOLLOWUP_SUGGEST_ENABLED", "1") == "1"
# 模型选择链：env → 后台分配 → 默认（本地豆包 lite 端点不通时 env 设 deepseek-flash）
FOLLOWUP_SUGGEST_MODEL = _model_with_override(
    "FOLLOWUP_SUGGEST_MODEL", "followup_suggest", "deepseek-flash")
# ==================== 内容安全分级审核（T54，2026-12-09） ====================
# 设计 plans/admin-ops-2026-12.md（D1 自研先行 + API 预留 / D2 分级阶梯）：
# 关键词分级预筛 → 工单 + 分级自动冻结（低1/中2/高3/极高4 → 0/1/3/7 天）；
# 复核层默认全关 = 零 LLM 消耗（白日纪律），谷时开启后异步复核防误报。
# 内容安全 API 预留位（D1）：配置后优先走外部审核 API（阿里云/易盾约 2 元/千条），
# 未配置 = 关键词定级直出（零成本零外部依赖）。契约：POST {"content"} → {"level": 0-4}
MODERATION_REVIEW_API_URL = os.getenv("MODERATION_REVIEW_API_URL", "")
# flash LLM 分类复核总开关（默认关；开启后仅谷时窗口执行）
MODERATION_LLM_REVIEW = os.getenv("MODERATION_LLM_REVIEW", "0") == "1"
MODERATION_LLM_MODEL = os.getenv("MODERATION_LLM_MODEL", "deepseek-flash")
# 复核谷时窗口（北京时小时集合，DeepSeek 峰谷价差）
_MOD_HOURS = os.getenv("MODERATION_REVIEW_HOURS", "23,0,1,2,3,4,5")
MODERATION_REVIEW_HOURS = {int(x) for x in _MOD_HOURS.split(",")
                           if x.strip().lstrip("-").isdigit()}

MEMORY_WORKING_WINDOW = int(_syscfg("memory_working_window"))             # 工作记忆条数（最近 N 条永不折叠）
MEMORY_TRIGGER_CHARS = int(_syscfg("memory_trigger_chars"))               # 触发阈值：会话总字数
MEMORY_FOLD_MIN_MESSAGES = int(_syscfg("memory_fold_min_messages"))       # 单次折叠最小条数（烧钱护栏，设 1 = 字面口径）
MEMORY_FOLD_MIN_CHARS = int(_syscfg("memory_fold_min_chars"))
MEMORY_FOLD_INPUT_MAX_CHARS = int(_syscfg("memory_fold_input_max_chars")) # 单次折叠输入上限
MEMORY_MAX_ITEMS = int(_syscfg("memory_max_items"))                       # 长期记忆条数上限（超限丢最旧）
MEMORY_MAX_CHARS = int(_syscfg("memory_max_chars"))                       # 长期记忆字数上限（每轮注入，别开大）
MEMORY_FOLD_TIMEOUT_S = int(_syscfg("memory_fold_timeout_s"))
MEMORY_FOLD_DAILY_MAX = int(_syscfg("memory_fold_daily_max"))             # 每用户每日折叠次数上限

# ==================== 对话沉淀候选区（T6-P1，2026-11-21） ====================
# 设计 plans/planet-candidates-2026-11.md：对话后 AI 生成候选笔记进入候选区，
# 人确认晋升星球笔记（写回提案制）。护栏同折叠 worker：阈值/每日限额/
# in-flight 防重/异常全吞。
CANDIDATE_MODEL = _model_with_override("CANDIDATE_MODEL", "candidate_gen", "deepseek-flash")
CANDIDATE_ENABLED = bool(_syscfg("candidate_enabled"))                    # 候选生成总开关
CANDIDATE_TRIGGER_MSGS = int(_syscfg("candidate_trigger_msgs"))           # 触发阈值：会话条数 ≥N
CANDIDATE_TRIGGER_CHARS = int(_syscfg("candidate_trigger_chars"))         # 触发阈值：会话字数
CANDIDATE_INPUT_MAX_CHARS = int(_syscfg("candidate_input_max_chars"))     # 单次生成输入上限
CANDIDATE_DAILY_MAX = int(_syscfg("candidate_daily_max"))                 # 每用户每日候选上限
CANDIDATE_TIMEOUT_S = int(_syscfg("candidate_timeout_s"))                 # LLM 硬超时

# 笔记 AI 字段（知识星球 P2，2026-11-21）：摘要/标签自动填充 + 源变检测
NOTE_FIELD_MODEL = _model_with_override("NOTE_FIELD_MODEL", "note_fields", "deepseek-flash")
NOTE_FIELDS_ENABLED = bool(_syscfg("note_fields_enabled"))                # AI 字段总开关
NOTE_FIELDS_DAILY_MAX = int(_syscfg("note_fields_daily_max"))             # 每用户每日填充上限
NOTE_FIELDS_TIMEOUT_S = int(_syscfg("note_fields_timeout_s"))             # LLM 硬超时
MEMORY_ORGANIZE_DELETE_DAILY_MAX = int(_syscfg("memory_organize_delete_daily_max"))  # 自整理删除：每用户每日删条数上限（安全事故教训后设的硬护栏）
# 记忆定期自动整理（2026-10-25）：系统节流调度模型整理记忆——与 organize 工具护栏并存
MEMORY_ORGANIZE_AUTO_ENABLED = os.getenv("MEMORY_ORGANIZE_AUTO_ENABLED", "1") == "1"     # 自动整理开关
MEMORY_ORGANIZE_AUTO_INTERVAL_HOURS = int(os.getenv("MEMORY_ORGANIZE_AUTO_INTERVAL_HOURS", "24"))  # 每用户最小整理间隔（Redis TTL）
MEMORY_ORGANIZE_AUTO_MIN_ITEMS = int(os.getenv("MEMORY_ORGANIZE_AUTO_MIN_ITEMS", "8"))   # 记忆条目数阈值（低于不整理）
MEMORY_ORGANIZE_AUTO_DELETE_MAX = int(os.getenv("MEMORY_ORGANIZE_AUTO_DELETE_MAX", "10"))  # 单次自动整理删除上限（超出保留不删）

# 聊天模式自主路由（2026-10-22）：每轮消息判定娱乐/工作，模型自主切换
CHAT_MODE_ROUTER_LLM = os.getenv("CHAT_MODE_ROUTER_LLM", "1") == "1"   # 关键词无信号时豆包 lite 兜底判定（0=纯关键词零成本）
CHAT_MODE_ROUTER_MODEL = os.getenv("CHAT_MODE_ROUTER_MODEL", _DOUBAO_LITE)  # 判定模型（轻量即可）
# T33-C4（2026-12-03）：判定去阻塞超时——to_thread 并行 + 超时保持现状（判定是增强不是阻塞）
CHAT_MODE_ROUTER_TIMEOUT = float(os.getenv("CHAT_MODE_ROUTER_TIMEOUT", "1.5"))  # 判定超时秒

# T30 P2-10 云端第一跳意图路由（2026-12-01）：对声明 cloud_intent_v1 feature 的
# 新 exe，云端在主对话第一跳生成意图决策随 chat_request 下发（规则覆盖 ≥90% 免模型，
# 长低置信才豆包 lite 兜底）。总熔断关=不下发（本地 legacy 完整兜底，回滚零成本）；
# 旧 exe 未声明 feature 天然不生成零成本。
INTENT_ROUTER_ENABLED = os.getenv("INTENT_ROUTER_ENABLED", "1") == "1"       # 总熔断
INTENT_ROUTER_LLM = os.getenv("INTENT_ROUTER_LLM", "1") == "1"              # LLM 兜底开关（关=规则结果直下）
INTENT_ROUTER_MODEL = os.getenv("INTENT_ROUTER_MODEL", CHAT_MODE_ROUTER_MODEL)  # 兜底判定模型（轻量即可）
INTENT_ROUTER_LLM_TIMEOUT = float(os.getenv("INTENT_ROUTER_LLM_TIMEOUT", "1.2"))  # ainvoke 超时秒
INTENT_ROUTER_MAX_CHARS = int(os.getenv("INTENT_ROUTER_MAX_CHARS", "1200"))      # 兜底输入截断
# T33-C4（2026-12-03）：桥接前等决策上限秒——规则路径早已并行算完零延迟，
# 只卡 LLM 兜底慢路径；超时=决策缺失，本地 orchestrator legacy 规则兜底
INTENT_AWAIT_TIMEOUT = float(os.getenv("INTENT_AWAIT_TIMEOUT", "0.35"))

# Agent 音色分配 — 气泡朗读按消息归属 Agent 选音色。
# T60（2026-12-10 用户立项「在 DeepSeek 基础上把豆包语音再加上」）：双源音色——
# speaker 带 provider 前缀（yuanai_core/pure/voice_providers.py 单一事实源），
# 恢复 per-agent 差异化（2026-09-11 原映射：小元=少年梓辛、分析=小鹤…）；
# 豆包凭据未配置时 parse_speaker 自动回退 DeepSeek tide（朗读降级不中断）。
# 管理端「Agent 音色分配」卡可改（admin 专属，T23-P0 口径）。
_DEFAULT_AGENT_VOICE_MAP = {
    "orchestrator": "volcano:zh_male_shaonianzixin_uranus_bigtts",   # 小元：少年梓辛（小男孩）
    "local": "volcano:zh_male_shaonianzixin_uranus_bigtts",          # 本机小元：同音
    "analysis": "volcano:zh_female_xiaohe_uranus_bigtts",            # 数据分析：小鹤（女声）
    "collection": "volcano:zh_male_kailangdidi_uranus_bigtts",       # 数据采集：开朗弟弟
    "automation": "volcano:zh_female_qingxinnvsheng_uranus_bigtts",  # 自动化：清新女生
    "claude": "volcano:zh_male_yangguangqingnian_uranus_bigtts",     # Claude Code：阳光青年
}


def _load_agent_voices() -> dict:
    """从 models.json 读取自定义 Agent 音色分配，合并到默认映射"""
    result = dict(_DEFAULT_AGENT_VOICE_MAP)
    try:
        from utils.data_path import root_path as _root_path
        custom_path = _Path(_root_path()) / "data" / "models.json"
        if custom_path.exists():
            with open(custom_path, "r", encoding="utf-8") as f:
                data = _json.load(f)
            if isinstance(data, dict):
                custom = data.get("_agent_voices", {})
                if isinstance(custom, dict):
                    result.update(custom)
    except Exception:
        pass
    return result


AGENT_VOICE_MAP = _load_agent_voices()

# ===================== 成本护栏（注册/配额/功能开关） =====================
REGISTER_OPEN = bool(_syscfg("register_open"))   # 公开注册开关（默认关，用户由管理员后台创建）
DAILY_MESSAGE_QUOTA = int(_syscfg("daily_message_quota"))  # 每用户每日消息配额（admin 不限；0 = 不限）
# T23-P0（2026-11-22）：用户 Agent LLM 云端代理每用户每日调用配额（C6 绕过面收口）
AGENT_LLM_DAILY_LIMIT = int(_syscfg("agent_llm_daily_limit"))
VOICE_ENABLED = bool(_syscfg("voice_enabled"))    # 语音通话/朗读功能总开关

# ===================== 邮箱验证码登录（R1'，2026-11-05，零资质先行） =====================
# SMTP 未完整配置时 /auth/email-code 返回 503（与 VOICE_ENABLED 同模式）。
# 两种配置方式（选择链：env 优先 → 后台「设置 → 邮箱验证码」热配置，用户拍板
# 2026-11-05「不用手动配服务器」——后台粘贴邮箱+授权码即生效，零服务器操作）：
#   env：QQ SMTP_HOST=smtp.qq.com / 163 SMTP_HOST=smtp.163.com，SMTP_PASSWORD=授权码
#   后台：写 models.json `_smtp`（password 随 _apikeys 同套透明加密）
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "")            # 发件人显示名+地址（空 = SMTP_USER）
SMTP_USE_SSL = os.getenv("SMTP_USE_SSL", "1") == "1"
# 邮箱登录总开关（默认跟随 SMTP 配置；显式 EMAIL_LOGIN_ENABLED=0 可强制关闭）
EMAIL_LOGIN_ENABLED = os.getenv("EMAIL_LOGIN_ENABLED", "") != "0"
# N1 一账号多设备（2026-11-06）：每用户可绑定设备上限（换电脑零迁移）
AGENT_MAX_DEVICES_PER_USER = int(os.getenv("AGENT_MAX_DEVICES_PER_USER", "10"))
# 站点地址（验证码邮件「一键填入」链接用；本地联调可设 http://localhost:5173）
SITE_BASE_URL = os.getenv("SITE_BASE_URL", "https://cjyuanai.cn").rstrip("/")


def get_smtp_config() -> dict:
    """SMTP 配置选择链：env 优先（生产语义）→ 后台 models.json `_smtp` 热配置。
    返回 {"host","port","user","password","from_addr","use_ssl"}（未配置字段为空）。
    懒加载 models_file 避免导入环；热配置保存后立即生效（无需重启）。"""
    cfg = {
        "host": SMTP_HOST,
        "port": SMTP_PORT,
        "user": SMTP_USER,
        "password": SMTP_PASSWORD,
        "from_addr": SMTP_FROM,
        "use_ssl": SMTP_USE_SSL,
    }
    if cfg["host"] and cfg["user"] and cfg["password"]:
        return cfg
    try:
        from api.v1.models_file import read_models_file
        smtp = read_models_file().get("_smtp") or {}
        if isinstance(smtp, dict) and smtp.get("host") and smtp.get("user") and smtp.get("password"):
            cfg["host"] = smtp.get("host") or ""
            cfg["port"] = int(smtp.get("port") or 465)
            cfg["user"] = smtp.get("user") or ""
            cfg["password"] = smtp.get("password") or ""
            cfg["from_addr"] = smtp.get("from_addr") or smtp.get("user") or ""
            cfg["use_ssl"] = bool(smtp.get("use_ssl", True))
    except Exception:
        pass  # models.json 缺失/解密失败 → 视为未配置（503 兜底）
    return cfg

# ===================== C9 数据出境开关（2026-10-29，合规审计第 10 条） =====================
# 自定义模型 base_url 白名单：默认仅境内端点 + 本机联调；env 可追加（逗号分隔）。
# OVERSEAS_BASE_URL_ALLOWED=1 时才放行任意境外端点（默认关 = fail-closed 拒路由）。
LLM_BASE_URL_ALLOWLIST = [h.strip().lower() for h in os.getenv(
    "LLM_BASE_URL_ALLOWLIST",
    "api.deepseek.com,ark.cn-beijing.volces.com,127.0.0.1,localhost").split(",") if h.strip()]
OVERSEAS_BASE_URL_ALLOWED = os.getenv("OVERSEAS_BASE_URL_ALLOWED", "0") == "1"
# 境外公开数据检索（DDG 兜底搜索 / NCBI PubMed）：默认关。开启 = 检索查询出境，
# 须在《隐私政策》第三方清单披露（合规审计第 10 条）。
OVERSEAS_LOOKUP_ENABLED = os.getenv("OVERSEAS_LOOKUP_ENABLED", "0") == "1"

# 用户侧成本展示的盈利系数（2026-10-30）：实际 API 成本 × 系数 = 对用户展示的
# 「计费价」。仅影响展示，不影响后台真实成本口径；后台设定中心可改（热更新），
# env COST_PROFIT_MULTIPLIER 可覆盖
COST_PROFIT_MULTIPLIER = float(_syscfg("cost_profit_multiplier"))

# 单账号并发登录设备数上限（2026-10-30 用户拍板：5 台，超限踢最旧会话）
MAX_LOGIN_SESSIONS = int(os.getenv("MAX_LOGIN_SESSIONS", "5"))

# 回收站（2026-10-30 用户拍板）：普通对话 N 天未更新自动归档进回收站；
# 回收站内再放 N 天自动彻底清理（两级管道，惰性触发）
AUTO_ARCHIVE_DAYS = int(os.getenv("AUTO_ARCHIVE_DAYS", "365"))
RECYCLE_RETENTION_DAYS = int(os.getenv("RECYCLE_RETENTION_DAYS", "365"))

# 欠费限制门槛（2026-10-30 用户拍板）：显示金额（收款 − 系数成本）≤ -ARREARS_LIMIT
# 即欠费满该金额时限制聊天使用并提示缴费；0 = 不限制。
# 后台「设置 → 系统参数 → 欠费限制」可改（热更新），env ARREARS_LIMIT 可覆盖
ARREARS_LIMIT = float(_syscfg("arrears_limit"))
GIFT_AMOUNT = float(_syscfg("gift_amount"))

# ===================== 鉴权配置 =====================

_jwt = os.getenv("JWT_SECRET_KEY")
if not _jwt or _jwt == "change-me-to-a-random-secret":
    if os.getenv("APP_ENV") == "production":
        raise RuntimeError("JWT_SECRET_KEY 未设置，生产环境必须设置此环境变量")
    # 持久化到文件，避免重启后 token 全部失效
    # 2026-11-06 修复：exe 冻结模式 __file__ 在 _MEI 临时解包目录——config/
    # 目录不是真实文件夹（write_text FileNotFoundError 启动即崩）且临时目录
    # 退出即清；秘密必须落数据根（与 .env/身份/配置同地，见文件头注释）
    if getattr(sys, "frozen", False):
        _secret_file = _Path(frozen_data_root()) / ".jwt_secret"
    else:
        _secret_file = _Path(__file__).parent / ".jwt_secret"
    if _secret_file.exists():
        _jwt = _secret_file.read_text(encoding="utf-8").strip()
    else:
        _jwt = os.urandom(32).hex()
        _secret_file.write_text(_jwt, encoding="utf-8")
JWT_SECRET_KEY = _jwt
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_DAYS = 7

# ===================== Claude Code 桥接配置 =====================

# 独立桥接进程的 agent_id（即专属云账号的 user_id；0 = 未启用）
CLAUDE_BRIDGE_AGENT_ID = int(os.getenv("CLAUDE_BRIDGE_AGENT_ID", "0"))
# 允许使用 /chat/claude-stream 的用户名（逗号分隔；为空 = 仅 admin）
CLAUDE_BRIDGE_ALLOWED_USERNAMES = [u.strip() for u in os.getenv("CLAUDE_BRIDGE_ALLOWED_USERNAMES", "").split(",") if u.strip()]
# 审批超时（秒）
CLAUDE_BRIDGE_APPROVAL_TIMEOUT = int(os.getenv("CLAUDE_BRIDGE_APPROVAL_TIMEOUT", "120"))

# ===================== 数据库配置 =====================

MYSQL_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "database": "ai_agent",
}

REDIS_CONFIG = {
    "host": os.getenv("REDIS_HOST", "localhost"),
    "port": int(os.getenv("REDIS_PORT", "6379")),
    "db": int(os.getenv("REDIS_DB", "0")),
    # S2.2：requirepass（未设置时兼容本地裸 Redis）
    "password": os.getenv("REDIS_PASSWORD") or None,
}

# ===================== 系统配置 =====================

# ===================== 云数据库配置 =====================

CLOUD_MYSQL_CONFIG = {
    "host": os.getenv("CLOUD_MYSQL_HOST", ""),
    "port": int(os.getenv("CLOUD_MYSQL_PORT", "3306")),
    "user": os.getenv("CLOUD_MYSQL_USER", "root"),
    "database": os.getenv("CLOUD_MYSQL_DATABASE", "ai_agent"),
}

# ===================== 火山引擎 TOS 配置 =====================

TOS_CONFIG = {
    "access_key_id": os.getenv("TOS_ACCESS_KEY_ID", ""),
    "access_key_secret": os.getenv("TOS_ACCESS_KEY_SECRET", ""),
    "endpoint": os.getenv("TOS_ENDPOINT", ""),
    "bucket": os.getenv("TOS_BUCKET", ""),
    "region": os.getenv("TOS_REGION", ""),
}

# ===================== 备份配置 =====================

BACKUP_DIR = os.getenv("BACKUP_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "backups"))
BACKUP_RETENTION_COUNT = int(os.getenv("BACKUP_RETENTION_COUNT", "4"))

# ===================== 语音对话（火山引擎 RTC） =====================
# 前提：控制台开通「AI 音视频互动方案」→ 创建 RTC 应用（AppId/AppKey）
#      → IAM 密钥管理创建 AK/SK → 豆包语音控制台开通 ASR/TTS（各自 AppId + AccessToken）
VOLCANO_ACCESS_KEY = os.getenv("VOLCANO_ACCESS_KEY", "")        # IAM AccessKey（调用 OpenAPI）
VOLCANO_SECRET_KEY = os.getenv("VOLCANO_SECRET_KEY", "")        # IAM SecretKey
VOLCANO_RTC_APP_ID = os.getenv("VOLCANO_RTC_APP_ID", "")        # RTC 应用 AppId
VOLCANO_RTC_APP_KEY = os.getenv("VOLCANO_RTC_APP_KEY", "")      # RTC 应用 AppKey（Token 签名密钥）
VOICE_LLM_ENDPOINT_ID = os.getenv("VOICE_LLM_ENDPOINT_ID", "")  # 火山方舟推理接入点 ID（语音对话 LLM）
VOICE_ASR_APP_ID = os.getenv("VOICE_ASR_APP_ID", "")            # 豆包语音控制台 ASR AppId
VOICE_ASR_ACCESS_TOKEN = os.getenv("VOICE_ASR_ACCESS_TOKEN", "")  # 豆包语音控制台 ASR AccessToken
VOICE_TTS_PROVIDER = os.getenv("VOICE_TTS_PROVIDER", "deepseek")  # deepseek（默认，2026-11-14 换）/ volcano（旧豆包链路回退）
VOICE_TTS_APP_ID = os.getenv("VOICE_TTS_APP_ID", "")            # 豆包语音控制台 TTS AppId（volcano 分支用）
VOICE_TTS_ACCESS_TOKEN = os.getenv("VOICE_TTS_ACCESS_TOKEN", "")  # 豆包语音控制台 TTS AccessToken（volcano 分支用）

# 语音模型配置（易淘汰项，后台「模型配置」页可改：models.json _voice_config，
# PUT /admin/voice-config 热更新 reload_voice_config；env 优先）
_DEFAULT_VOICE_CONFIG = {
    "tts_model": "seed-tts-2.0",                             # 语音合成大模型（2026-10 官方最新；X-Api-Resource-Id）
    "tts_voice": "zh_female_xiaohe_uranus_bigtts",           # 气泡朗读默认音色（2.0 系列 uranus）
    "tts_voice_bot": "zh_male_shaonianzixin_uranus_bigtts",  # 通话机器人音色（小元：少年梓辛）
    "asr_resource": "volc.bigasr.sauc.concurrent",           # ASR 大模型资源（本地实测并发版已授权）
    "tts_resource": "volc.service_type.10029",               # TTS 双向通道资源
}


def _load_voice_config() -> dict:
    result = dict(_DEFAULT_VOICE_CONFIG)
    try:
        from utils.data_path import root_path as _root_path
        custom_path = _Path(_root_path()) / "data" / "models.json"
        if custom_path.exists():
            with open(custom_path, "r", encoding="utf-8") as f:
                data = _json.load(f)
            if isinstance(data, dict):
                custom = data.get("_voice_config", {})
                if isinstance(custom, dict):
                    result.update(custom)
    except Exception:
        pass
    return result


VOICE_CONFIG = _load_voice_config()


def _voice_with_override(env_key: str, cfg_key: str, default: str) -> str:
    return os.getenv(env_key) or VOICE_CONFIG.get(cfg_key) or default


VOICE_TTS_MODEL = _voice_with_override("VOICE_TTS_MODEL", "tts_model", "seed-tts-2.0")
VOICE_TTS_VOICE = _voice_with_override("VOICE_TTS_VOICE", "tts_voice", "tide")  # 气泡朗读默认音色（deepseek：stella/tide；volcano 分支沿用旧值则 .env 覆盖）
VOICE_TTS_VOICE_BOT = _voice_with_override("VOICE_TTS_VOICE_BOT", "tts_voice_bot", "zh_male_shaonianzixin_uranus_bigtts")  # 通话机器人音色
VOICE_ASR_RESOURCE_ID = _voice_with_override("VOICE_ASR_RESOURCE_ID", "asr_resource", "volc.bigasr.sauc.concurrent")  # ASR 资源


def reload_voice_config() -> None:
    """后台语音配置改动后热更新（voice router 均为函数内惰性 import，即时生效）"""
    global VOICE_TTS_MODEL, VOICE_TTS_VOICE, VOICE_TTS_VOICE_BOT, VOICE_ASR_RESOURCE_ID, VOICE_TTS_RESOURCE_ID
    VOICE_CONFIG.clear()
    VOICE_CONFIG.update(_load_voice_config())
    VOICE_TTS_MODEL = _voice_with_override("VOICE_TTS_MODEL", "tts_model", "seed-tts-2.0")
    VOICE_TTS_VOICE = _voice_with_override("VOICE_TTS_VOICE", "tts_voice", "tide")
    VOICE_TTS_VOICE_BOT = _voice_with_override("VOICE_TTS_VOICE_BOT", "tts_voice_bot", "zh_male_shaonianzixin_uranus_bigtts")
    VOICE_ASR_RESOURCE_ID = _voice_with_override("VOICE_ASR_RESOURCE_ID", "asr_resource", "volc.bigasr.sauc.concurrent")
    VOICE_TTS_RESOURCE_ID = _voice_with_override("VOICE_TTS_RESOURCE_ID", "tts_resource", "volc.service_type.10029")

# ---- 语音调参（原散落在 voice/router.py 的字面量，统一下沉至此，.env 可覆盖） ----
VOICE_ASR_VOLUME_GAIN = float(os.getenv("VOICE_ASR_VOLUME_GAIN", "1"))
VOICE_ASR_STREAM_MODE = int(os.getenv("VOICE_ASR_STREAM_MODE", "1"))
VOICE_ASR_END_WINDOW_SIZE = int(os.getenv("VOICE_ASR_END_WINDOW_SIZE", "500"))
VOICE_ASR_FORCE_TO_SPEECH_TIME = int(os.getenv("VOICE_ASR_FORCE_TO_SPEECH_TIME", "500"))
VOICE_TTS_PITCH_RATE = float(os.getenv("VOICE_TTS_PITCH_RATE", "1"))
VOICE_TTS_SPEECH_RATE = float(os.getenv("VOICE_TTS_SPEECH_RATE", "1"))
# 气泡朗读语速（int [-50,100]，100=2.0x；火山 v3 unidirectional 的 speech_rate 语义，
# 与上面 RTC 双向通道的 float 倍率 SPEECH_RATE 完全不同，勿混用）
VOICE_TTS_SPEECH_RATE_BUBBLE = int(os.getenv("VOICE_TTS_SPEECH_RATE_BUBBLE", "0"))
# 气泡朗读单请求最大字数（前端已按句分段，正常不会触发；0=不限）
VOICE_TTS_MAX_CHARS = int(os.getenv("VOICE_TTS_MAX_CHARS", "3000"))
# 流式帧聚合阈值：音频累计到该字节数才发一帧（≈1s @24kHz/64kbps；太小=碎帧断续）
VOICE_TTS_CHUNK_BYTES = int(os.getenv("VOICE_TTS_CHUNK_BYTES", "8192"))
VOICE_TTS_RESOURCE_ID = _voice_with_override("VOICE_TTS_RESOURCE_ID", "tts_resource", "volc.service_type.10029")
VOICE_LLM_MAX_TOKENS = int(os.getenv("VOICE_LLM_MAX_TOKENS", "1024"))
VOICE_LLM_TEMPERATURE = float(os.getenv("VOICE_LLM_TEMPERATURE", "0.1"))
VOICE_LLM_TOP_P = float(os.getenv("VOICE_LLM_TOP_P", "0.3"))
VOICE_LLM_PREFILL = os.getenv("VOICE_LLM_PREFILL", "true").lower() == "true"
VOICE_LLM_HISTORY_LENGTH = int(os.getenv("VOICE_LLM_HISTORY_LENGTH", "3"))


# ===================== 后台设定中心：热更新函数（2026-10-17） =====================
# 消费侧多为函数内惰性 import，重赋模块属性即热生效；lc 的模块级快照由
# reload 主动同步刷新。

def reload_system_config() -> None:
    """_system_config 改动后热更新：重算全部覆盖链派生量 + 同步 lc 快照"""
    global SYSTEM_CONFIG, SELF_REPORT_TEMPLATE, CHAT_SYSTEM_PROMPT, CAPABILITY_NOTE
    global REASONING_EFFORT, MEMORY_ENABLED, MEMORY_WORKING_WINDOW, MEMORY_TRIGGER_CHARS
    global MEMORY_FOLD_MIN_MESSAGES, MEMORY_FOLD_MIN_CHARS, MEMORY_FOLD_INPUT_MAX_CHARS
    global MEMORY_MAX_ITEMS, MEMORY_MAX_CHARS, MEMORY_FOLD_TIMEOUT_S
    global MEMORY_FOLD_DAILY_MAX, MEMORY_ORGANIZE_DELETE_DAILY_MAX
    global CANDIDATE_ENABLED, CANDIDATE_TRIGGER_MSGS, CANDIDATE_TRIGGER_CHARS
    global CANDIDATE_INPUT_MAX_CHARS, CANDIDATE_DAILY_MAX, CANDIDATE_TIMEOUT_S
    global NOTE_FIELDS_ENABLED, NOTE_FIELDS_DAILY_MAX, NOTE_FIELDS_TIMEOUT_S
    global REGISTER_OPEN, DAILY_MESSAGE_QUOTA, AGENT_LLM_DAILY_LIMIT
    global VOICE_ENABLED, MODEL_PRICING
    global COST_PROFIT_MULTIPLIER, ARREARS_LIMIT, GIFT_AMOUNT

    SYSTEM_CONFIG.clear()
    SYSTEM_CONFIG.update(_load_system_config())
    SELF_REPORT_TEMPLATE = str(_syscfg("self_report_template"))
    CHAT_SYSTEM_PROMPT = str(_syscfg("chat_system_prompt")) or DEFAULT_CHAT_SYSTEM_PROMPT
    CAPABILITY_NOTE = str(_syscfg("capability_note"))
    REASONING_EFFORT = str(_syscfg("reasoning_effort"))
    MEMORY_ENABLED = bool(_syscfg("memory_enabled"))
    MEMORY_WORKING_WINDOW = int(_syscfg("memory_working_window"))
    MEMORY_TRIGGER_CHARS = int(_syscfg("memory_trigger_chars"))
    MEMORY_FOLD_MIN_MESSAGES = int(_syscfg("memory_fold_min_messages"))
    MEMORY_FOLD_MIN_CHARS = int(_syscfg("memory_fold_min_chars"))
    MEMORY_FOLD_INPUT_MAX_CHARS = int(_syscfg("memory_fold_input_max_chars"))
    MEMORY_MAX_ITEMS = int(_syscfg("memory_max_items"))
    MEMORY_MAX_CHARS = int(_syscfg("memory_max_chars"))
    MEMORY_FOLD_TIMEOUT_S = int(_syscfg("memory_fold_timeout_s"))
    MEMORY_FOLD_DAILY_MAX = int(_syscfg("memory_fold_daily_max"))
    MEMORY_ORGANIZE_DELETE_DAILY_MAX = int(_syscfg("memory_organize_delete_daily_max"))
    CANDIDATE_ENABLED = bool(_syscfg("candidate_enabled"))
    CANDIDATE_TRIGGER_MSGS = int(_syscfg("candidate_trigger_msgs"))
    CANDIDATE_TRIGGER_CHARS = int(_syscfg("candidate_trigger_chars"))
    CANDIDATE_INPUT_MAX_CHARS = int(_syscfg("candidate_input_max_chars"))
    CANDIDATE_DAILY_MAX = int(_syscfg("candidate_daily_max"))
    CANDIDATE_TIMEOUT_S = int(_syscfg("candidate_timeout_s"))
    NOTE_FIELDS_ENABLED = bool(_syscfg("note_fields_enabled"))
    NOTE_FIELDS_DAILY_MAX = int(_syscfg("note_fields_daily_max"))
    NOTE_FIELDS_TIMEOUT_S = int(_syscfg("note_fields_timeout_s"))
    REGISTER_OPEN = bool(_syscfg("register_open"))
    DAILY_MESSAGE_QUOTA = int(_syscfg("daily_message_quota"))
    AGENT_LLM_DAILY_LIMIT = int(_syscfg("agent_llm_daily_limit"))
    VOICE_ENABLED = bool(_syscfg("voice_enabled"))
    COST_PROFIT_MULTIPLIER = float(_syscfg("cost_profit_multiplier"))
    ARREARS_LIMIT = float(_syscfg("arrears_limit"))
    GIFT_AMOUNT = float(_syscfg("gift_amount"))
    MODEL_PRICING = dict(_MODEL_PRICING_DEFAULTS)
    try:
        _pricing_env = os.getenv("MODEL_PRICING_JSON", "")
        if _pricing_env:
            MODEL_PRICING = {**MODEL_PRICING, **json.loads(_pricing_env)}
    except Exception:
        pass
    _pricing_syscfg = _syscfg("model_pricing")
    if isinstance(_pricing_syscfg, dict) and _pricing_syscfg:
        MODEL_PRICING = {**MODEL_PRICING, **_pricing_syscfg}
    # 同步 lc 模块级快照（REASONING_EFFORT / dsllm / seed）
    try:
        import yuanai_core.core.lc as _lc
        _lc.REASONING_EFFORT = REASONING_EFFORT
    except Exception:
        pass


def reload_models_registry() -> None:
    """模型清单热更新：MODELS + MODEL_NAMES + lc.dsllm/seed 全链路刷新
    （修「新加模型走不了 DeepSeek/豆包通道，重启才生效」的缺口）"""
    global MODELS, MODEL_NAMES
    MODELS.clear()
    MODELS.update(_load_models())
    MODEL_NAMES[:] = list(MODELS.keys())
    try:
        import yuanai_core.core.lc as _lc
        _lc.refresh_model_lists()
    except Exception:
        pass


def reload_agent_voices() -> None:
    """Agent 音色分配热更新（修「用户设置页改音色写盘但内存不刷新」的缺口）"""
    AGENT_VOICE_MAP.clear()
    AGENT_VOICE_MAP.update(_load_agent_voices())


# T62 阶段 0（2026-12-10）大表/积压预警阈值——/health 超阈值判 degraded，
# 火山云监控按此告警（ai_chat 行数达预警后跑 scripts/archive_messages.py 归档）
CHAT_TABLE_WARN_ROWS = 5_000_000
JOBS_BACKLOG_WARN = 500
