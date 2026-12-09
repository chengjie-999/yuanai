"""后台管理 — 内容安全（T54 2026-12-09）：审核标准文档 + 误报关单处理。

审核标准单事实源 = docs/moderation-standards.md（仓库文件）——本端点只读该文件
渲染到后台「举报工单」页，改仓库文档即改后台展示（单事实源纪律，同 llms.txt
智能体面）。AI 起草 + 管理员在仓库修订，完成「共同编写」闭环。"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from api.v1.middleware import require_admin
from db.session import get_db

router = APIRouter(tags=["admin"])  # 无 prefix：由主 router 统一加 /admin


class ReportVerdictBody(BaseModel):
    note: str = ""


@router.get("/moderation/standards")
async def moderation_standards(request: Request):
    """审核标准文档（读仓库 docs/moderation-standards.md；仅 admin）"""
    require_admin(request)
    import os
    from utils.data_path import root_path
    path = os.path.join(root_path(), "docs", "moderation-standards.md")
    try:
        with open(path, encoding="utf-8") as f:
            return {"ok": True, "content": f.read()}
    except Exception:
        raise HTTPException(status_code=404, detail="审核标准文档不存在")


@router.post("/reports/{report_id}/false-positive")
async def report_false_positive(report_id: int, body: ReportVerdictBody,
                                request: Request):
    """T54 误报关单（一键）：关单 + 该单触发的自动冻结（仍生效时）一并解除。
    人工复核判定自动审核误判时使用；加重走既有 /admin/users/freeze。"""
    require_admin(request)
    res = get_db().resolve_report_false_positive(report_id, body.note or "")
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail="工单不存在")
    return res
