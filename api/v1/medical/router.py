"""
医学与生命科学 API — 物种导航 / PubMed 文献检索 / 药物可行性评估

T23-P2（2026-11-22）：物种映射与 NCBI eutils 调用不再复制副本——统一
import 自 yuanai_core/tools/pubmed_tools.py（LangChain 工具版，单一事实源；
tools 包自动发现 19 个共享工具均为轻依赖，api 进程 import 无副作用）。
此前复制原因注释的 agent/tools（38 个专用工具含 selenium）不涉及——本文件
从未 import agent.tools。
"""
import logging
from typing import Dict, List

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

# T23-P2：单一事实源（原副本与源零漂移，diff 验证后替换；源版 timeout=15
# + C10 合规 UA + webenv 字段，优于原副本）
from yuanai_core.tools.pubmed_tools import (
    SPECIES_MESH, _eutils_request, _parse_esearch, _parse_efetch,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/medical", tags=["medical"])


def _canonical_species() -> List[Dict[str, str]]:
    """从映射表提取去重后的规范物种列表（每个 MeSH 术语取第一个中文名）"""
    seen: Dict[str, str] = {}
    for name, mesh in SPECIES_MESH.items():
        if mesh not in seen:
            seen[mesh] = name
    return [{"name": name, "mesh": mesh} for mesh, name in seen.items()]


# ===================== 端点 =====================


@router.get("/species")
def get_species() -> Dict:
    """物种导航：返回 {species: [{name, mesh}]}，name 为中文规范名，mesh 为 MeSH 术语"""
    return {"species": _canonical_species()}


@router.get("/search")
def search_pubmed(q: str, max_results: int = Query(10, alias="max")) -> Dict:
    """PubMed 文献检索：esearch 取 ID 列表 + efetch 取标题/作者/期刊/摘要

    - q: 检索关键词（如 'metformin diabetes'）
    - max: 返回条数，1-50，默认 10
    - 成功返回 {total, articles: [{pmid, title, authors, journal, year, abstract, url}]}
    - NCBI 不可达 / 解析失败时返回 502，不抛 500
    """
    q = (q or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="检索关键词不能为空")
    max_results = min(max(max_results, 1), 50)

    # C9（2026-10-29）出境开关：NCBI 为境外检索，默认关闭（合规审计第 10 条）；
    # 开启须在《隐私政策》第三方清单披露
    from config.settings import OVERSEAS_LOOKUP_ENABLED
    if not OVERSEAS_LOOKUP_ENABLED:
        raise HTTPException(status_code=503,
                            detail="PubMed 检索当前未开启（数据出境开关 OVERSEAS_LOOKUP_ENABLED=0）")

    try:
        # 第一步：esearch 按相关性取 PMID 列表
        search_xml = _eutils_request("esearch.fcgi", {
            "db": "pubmed", "term": q,
            "retmax": str(max_results), "sort": "relevance",
        })
        search_result = _parse_esearch(search_xml)

        if not search_result["ids"]:
            return {"total": 0, "articles": []}

        # 第二步：efetch 取文章详情（含摘要）
        fetch_xml = _eutils_request("efetch.fcgi", {
            "db": "pubmed",
            "id": ",".join(search_result["ids"]),
            "rettype": "abstract",
        })
        articles = _parse_efetch(fetch_xml)
        return {"total": search_result["count"], "articles": articles}
    except HTTPException:
        raise
    except Exception as e:
        logger.warning("PubMed 检索失败 q=%s: %s", q, e)
        raise HTTPException(
            status_code=502,
            detail="PubMed 检索失败，请稍后重试（可到对话中委派生命科学 Agent 检索）",
        )


class FeasibilityRequest(BaseModel):
    drug: str = Field(..., min_length=1, max_length=100, description="药物名称")
    disease: str = Field(..., min_length=1, max_length=100, description="疾病/适应症")


@router.post("/feasibility")
def assess_drug_feasibility(body: FeasibilityRequest) -> Dict:
    """药物可行性评估：LLM 综合判断 → {verdict: '高'|'中'|'低', reason, confidence}

    思路参考 yuanai_core/tools/pubmed_tools.py 的 assess_drug_feasibility：
    从证据充分度、安全性、机制合理性三个维度打分。
    """
    drug = body.drug.strip()
    disease = body.disease.strip()
    if not drug or not disease:
        raise HTTPException(status_code=400, detail="药物名称和疾病不能为空")

    prompt = (
        "你是医学与生命科学专家，请评估药物对疾病的可行性。\n\n"
        f"药物: {drug}\n"
        f"疾病/适应症: {disease}\n\n"
        "评估维度（综合 PubMed 临床证据、药理学机制、安全性信号）:\n"
        "1. 证据充分度：有无获批/临床试验/高质量研究支持\n"
        "2. 安全性：已知不良反应、毒性、禁忌症\n"
        "3. 机制合理性：作用靶点与疾病通路是否相关\n\n"
        "只返回 JSON（不要其他文字），格式: {\"verdict\": \"高\"|\"中\"|\"低\", "
        "\"confidence\": 0到1之间的小数, \"reason\": \"一段中文分析(2-4句话，说明依据)\"}\n"
        "verdict 含义: 高=证据充分可行性高, 中=证据有限需谨慎, 低=证据不足或风险高"
    )

    try:
        from yuanai_core.core.lc import call_llm
        from langchain_core.messages import HumanMessage

        result = call_llm(
            [HumanMessage(content=prompt)],
            model_name="deepseek-v4-pro",
            temperature=0.1,
        )
    except Exception as e:
        logger.warning("药物可行性评估 LLM 初始化失败: %s", e)
        raise HTTPException(status_code=502, detail="评估服务暂不可用（LLM 未配置），请稍后重试")

    if not result:
        raise HTTPException(status_code=502, detail="评估服务暂不可用（模型调用失败），请稍后重试")

    parsed = _parse_feasibility_json(result)
    verdict = parsed.get("verdict", "")
    if verdict not in ("高", "中", "低"):
        # 兜底：从文本中匹配
        for v in ("高", "中", "低"):
            if v in verdict:
                verdict = v
                break
        else:
            verdict = "中"
    try:
        confidence = float(parsed.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    confidence = min(max(confidence, 0.0), 1.0)
    reason = parsed.get("reason", "") or result[:500]

    return {"verdict": verdict, "reason": reason, "confidence": round(confidence, 2)}


def _parse_feasibility_json(text: str) -> Dict:
    """从 LLM 输出中稳健提取 JSON（容忍 markdown 代码块/前后缀文字）"""
    import json as _json
    import re

    text = text.strip()
    # 去掉 ```json ... ``` 代码块
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    else:
        # 提取第一个 { ... } 块
        brace = re.search(r"\{.*\}", text, re.S)
        if brace:
            text = brace.group(0)
    try:
        data = _json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        # 无法解析时从文本中抓取 verdict / confidence
        v = re.search(r"[\"']verdict[\"']\s*[:：]\s*[\"']([高中低])[\"']", text)
        c = re.search(r"[\"']confidence[\"']\s*[:：]\s*([0-9.]+)", text)
        return {
            "verdict": v.group(1) if v else "",
            "confidence": float(c.group(1)) if c else 0.5,
            "reason": text[:500],
        }
