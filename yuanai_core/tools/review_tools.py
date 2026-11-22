TOOL_CATEGORY = "general"

"""审查者模式（T25 缺口④，2026-11-22 用户拍板「全部打通」）——轻量落地

Claude Code 审查者模式在本项目的对应物：分析脚本产出的全量看板（HTML 数百
KB 级）主模型不应读全文——`review_dashboard` 把全量产物交给独立审查调用
（豆包 lite 级模型）读全文出结构化结论，主模型只拿结论（省 token 且结论
更可靠——本次 4 路并行审计即此模式的一次人工演示）。

护栏：产物文本 5 万字截断、失败返回人话（不炸工具链路）。
"""
import logging
import os
import re

from langchain_core.tools import tool

logger = logging.getLogger(__name__)

_MAX_CHARS = 50000      # 审查输入上限（超限截断——全量 HTML 剥标签后仍可能超大）
_TIMEOUT_S = 120

_REVIEW_PROMPT = (
    "你是数据分析审查员。以下是分析产物的完整数据内容，请通读后输出结构化审查结论。\n"
    "只返回 JSON（不要其他文字）：\n"
    '{"verdict": "好|中|差", "summary": "一段中文总结(2-3句：结论是什么)", '
    '"key_findings": ["要点1", "要点2", ...最多5条], '
    '"risks": ["风险/局限1", ...最多3条，无则空数组], '
    '"suggestion": "一句话后续建议"}'
)


def _load_dashboard_text(dash_key: str) -> str:
    """看板缓存 → 纯文本（剥 HTML 标签）；文件不存在返回空串"""
    if not re.fullmatch(r"[0-9a-f]{32}", dash_key or ""):
        return ""
    from utils.data_path import root_path
    path = os.path.join(root_path(), "data", "analysis", "dashboards", f"{dash_key}.html")
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            html = f.read()
    except OSError:
        return ""
    text = re.sub(r"<style[\s\S]*?</style>", " ", html)
    text = re.sub(r"<script[\s\S]*?</script>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()[:_MAX_CHARS]


@tool
def review_dashboard(dash_key: str, focus: str = "") -> str:
    """审查分析看板全量数据并返回结论。dash_key 是分析完成消息里的看板缓存键
    （32 位 hex）；focus 可选（审查侧重点，如「关注异常值」「评估结论可信度」）。
    场景：用户要深入解读分析结果时调用——主流程只看 KPI 摘要，本工具把全量
    数据交给独立审查读取，返回结论/要点/风险/建议。"""
    text = _load_dashboard_text(dash_key or "")
    if not text:
        return ("看板数据不可用：缓存已过期或键无效。可重新运行分析脚本生成新看板，"
                "或直接基于消息中的 KPI 摘要解读。")
    from yuanai_core.core.lc import call_llm
    from langchain_core.messages import HumanMessage
    prompt = _REVIEW_PROMPT + f"\n\n审查侧重点：{focus}" if focus else _REVIEW_PROMPT
    try:
        result = call_llm(
            [HumanMessage(content=f"【全量分析数据】\n{text}\n\n{prompt}")],
            model_name="deepseek-flash", temperature=0.1,
        )
    except Exception as e:
        logger.warning("审查调用失败: %s", e)
        return f"审查暂不可用（{type(e).__name__}），请稍后重试或基于消息中的摘要解读"
    if not result:
        return "审查未返回结果，请稍后重试"
    import json as _json
    try:
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", result.strip())
        parsed = _json.loads(fence.group(1) if fence else result)
        if not isinstance(parsed, dict):
            raise ValueError
    except Exception:
        # 兜底：非 JSON 输出原样截断返回
        return result[:2000]
    out = f"【审查结论】{parsed.get('verdict', '')}｜{parsed.get('summary', '')}"
    for line in (parsed.get("key_findings") or [])[:5]:
        out += f"\n· {line}"
    risks = (parsed.get("risks") or [])[:3]
    if risks:
        out += "\n⚠ 风险/局限：" + "；".join(risks)
    sug = parsed.get("suggestion") or ""
    if sug:
        out += f"\n建议：{sug}"
    return out
