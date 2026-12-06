# -*- coding: utf-8 -*-
"""元素数据查询工具（T43-C3，2026-12-06）

云端统筹 / 本地统筹共用：对话问「锂和钠哪个更活泼」「铼为什么贵」时，
LLM 可直接查 IUPAC/NIST 公开数据再回答（而不是凭训练记忆）。
纯只读静态知识，TOOL_CATEGORY=general，gate 登记 L0。
"""
import json
import logging

from langchain_core.tools import tool

from yuanai_core.pure.elements import find_element, load_elements

logger = logging.getLogger(__name__)

TOOL_CATEGORY = "general"

# 索引返回的字段（空参数=要索引，不能把 120KB 全表塞进上下文）
_INDEX_KEYS = ("number", "symbol", "name_zh", "category_zh")

# 单元素返回的字段（summary 英文科普段保留，其余修剪）
_KEYS = ("number", "symbol", "name", "name_zh", "category_zh", "phase_zh",
         "period", "group", "atomic_mass", "density", "melt", "boil",
         "electronegativity", "ionization_energy", "electron_affinity",
         "atomic_radius", "electron_configuration", "summary")


def _compact(e: dict) -> dict:
    return {k: e.get(k) for k in _KEYS}


@tool
def get_element_data(symbol_or_name: str = "") -> str:
    """查询化学元素数据（IUPAC/NIST 公开数据）。

    参数：元素符号（如 Fe）、英文名（如 Iron）或中文名（如 铁）；留空返回
    118 元素索引（编号/符号/中文名/类别）。
    回答中引用具体元素时，用 markdown 链接格式 [中文名](element:符号)
    （如 [锂](element:Li)）标注，前端会渲染为可点击的元素卡片。"""
    try:
        if not symbol_or_name or not symbol_or_name.strip():
            index = [{k: e.get(k) for k in _INDEX_KEYS} for e in load_elements()["elements"]]
            return json.dumps(index, ensure_ascii=False)
        el = find_element(symbol_or_name)
        if not el:
            return json.dumps({"error": f"未找到元素「{symbol_or_name}」——可用符号/英文名/中文名查询，留空看索引"},
                              ensure_ascii=False)
        return json.dumps(_compact(el), ensure_ascii=False)
    except Exception as e:  # 数据文件缺失等异常 → 人话兜底，不让 LLM 拿到堆栈
        logger.warning("get_element_data failed: %s", e)
        return json.dumps({"error": "元素数据暂不可用，请基于通用化学知识回答"}, ensure_ascii=False)
