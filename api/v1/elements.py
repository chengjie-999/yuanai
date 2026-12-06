# -*- coding: utf-8 -*-
"""T43 元素周期表数据端点（2026-12-06）

数据=静态知识（IUPAC/NIST 来源公开数据），但按站点惯例登录后访问。
全表 118 元素一次下发（约 120KB），前端内存缓存，详情零请求。
数据文件由 scripts/build_elements_data.py 生成（vendored，来源 Bowserinator
Periodic-Table-JSON，MIT 许可）；加载器单点=yuanai_core/pure/elements.py
（与 get_element_data 工具同源）。
"""
from fastapi import APIRouter, HTTPException, Request

from yuanai_core.pure.elements import load_elements

router = APIRouter(prefix="/elements", tags=["elements"])


@router.get("")
async def list_elements(request: Request):
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="请先登录")
    return load_elements()
