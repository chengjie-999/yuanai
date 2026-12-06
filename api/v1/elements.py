# -*- coding: utf-8 -*-
"""T43 元素周期表数据端点（2026-12-06）

数据=静态知识（IUPAC/NIST 来源公开数据），但按站点惯例登录后访问。
全表 118 元素一次下发（约 120KB），前端内存缓存，详情零请求。
数据文件由 scripts/build_elements_data.py 生成（vendored，来源 Bowserinator
Periodic-Table-JSON，MIT 许可）。
"""
import json
import os
import threading

from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/elements", tags=["elements"])

_DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "elements_data.json")

# 模块级缓存（静态数据，启动读一次；锁防并发首次读）
_lock = threading.Lock()
_cache: dict | None = None


def _load_elements() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    with _lock:
        if _cache is None:
            with open(_DATA_PATH, encoding="utf-8") as f:
                _cache = json.load(f)
    return _cache


@router.get("")
async def list_elements(request: Request):
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="请先登录")
    return _load_elements()
