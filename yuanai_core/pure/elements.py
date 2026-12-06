# -*- coding: utf-8 -*-
"""元素数据加载器（T43-C3，2026-12-06）

api/v1/elements_data.json 的单一事实源加载点——API 端点（api/v1/elements.py）
与云端统筹工具（yuanai_core/tools/element_tools.py）共用，改数据只改
scripts/build_elements_data.py 一处。

纯 stdlib（纯模块纪律：禁 import config/langchain/db）。frozen exe 下
__file__ 是崩雷——数据文件经 spec datas 进 _MEIPASS，此处显式兼容。
"""
import json
import os
import sys
import threading

_lock = threading.Lock()
_cache = None


def _data_path() -> str:
    # frozen exe：spec datas 把 api/v1/elements_data.json 打包进 _MEIPASS
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        p = os.path.join(meipass, "api", "v1", "elements_data.json")
        if os.path.isfile(p):
            return p
    # 仓库布局：yuanai_core/pure/ → ../../api/v1/elements_data.json
    p = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "..", "..", "api", "v1", "elements_data.json"))
    return p


def load_elements() -> dict:
    """返回 {"elements": [...]}，模块级缓存；文件缺失抛 FileNotFoundError（调用方兜底）。"""
    global _cache
    if _cache is not None:
        return _cache
    with _lock:
        if _cache is None:
            with open(_data_path(), encoding="utf-8") as f:
                _cache = json.load(f)
    return _cache


def find_element(query: str):
    """按 符号(忽略大小写) / 英文名(忽略大小写) / 中文名 / 中文名包含 顺序匹配。

    返回元素 dict 或 None。空串返回 None。"""
    if not query:
        return None
    q = query.strip()
    if not q:
        return None
    elements = load_elements()["elements"]
    ci = q.lower()
    for e in elements:
        if e["symbol"].lower() == ci:
            return e
    for e in elements:
        if (e.get("name") or "").lower() == ci:
            return e
    for e in elements:
        if e.get("name_zh") == q:
            return e
    for e in elements:
        if q in (e.get("name_zh") or ""):
            return e
    return None
