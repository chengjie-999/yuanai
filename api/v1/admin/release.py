# -*- coding: utf-8 -*-
"""版本发布（T28 灰度发布，2026-11-28 用户立项）——管理员先行验收后放量。

服务器前端双目录：stable（全体用户）/ next（待验收新版）。
- GET  /admin/release        当前状态（stable/next 版本号 + 发布历史）
- POST /admin/release/promote  验收通过：next → stable（先备份 stable.bak，天然回滚）
- POST /admin/release/rollback 退回旧版：stable.bak 恢复

历史落 models.json `_release`（列表，新在前）；目录操作 shutil（Python 本地
代码——服务器命令最少化纪律）。版本号来自各目录 version.json（构建注入）。
"""
import json
import logging
import os
import shutil

from fastapi import APIRouter, HTTPException, Request

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/release", tags=["admin-release"])  # 聚合到 admin（/api/v1/admin）

_HTML_ROOT = os.getenv("FRONTEND_HTML_ROOT", "/usr/share/nginx/html")


def _require_admin(request: Request):
    from api.v1.middleware import require_admin
    require_admin(request)


def _version_of(sub: str) -> str:
    """读目录下 version.json 的 version 字段；缺失返回 '未知'"""
    try:
        with open(os.path.join(_HTML_ROOT, sub, "version.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
            return str(data.get("version", "未知"))
    except Exception:
        return "未知"


def _history() -> list:
    from api.v1.models_file import read_models_file
    h = read_models_file().get("_release") or []
    return h if isinstance(h, list) else []


def _record(action: str, version: str, username: str) -> None:
    """发布历史落 models.json _release（新在前，上限 20 条）"""
    from yuanai_core.pure.beijing_time import beijing_now
    from api.v1.models_file import update_models_file
    entry = {"action": action, "version": version,
             "username": username or "admin",
             "time": beijing_now().strftime("%Y-%m-%d %H:%M:%S")}

    def mut(data):
        h = data.get("_release") or []
        h = [e for e in h if isinstance(e, dict)] if isinstance(h, list) else []
        data["_release"] = ([entry] + h)[:20]
        return data
    update_models_file(mut)


@router.get("")
def release_status(request: Request):
    _require_admin(request)
    return {"stable": _version_of("stable"),
            "next": _version_of("next"),
            "pending_review": _version_of("stable") != _version_of("next"),
            "history": _history()[:10]}


@router.post("/promote")
def release_promote(request: Request):
    """验收通过：next → stable（stable 先备份 .bak——回滚依据）"""
    _require_admin(request)
    from api.v1.middleware import get_user_id
    stable = os.path.join(_HTML_ROOT, "stable")
    nxt = os.path.join(_HTML_ROOT, "next")
    if not os.path.isdir(nxt):
        raise HTTPException(status_code=400, detail="next 目录不存在（尚未部署新版本）")
    if _version_of("stable") == _version_of("next"):
        raise HTTPException(status_code=400, detail="stable 与 next 版本一致，无需放量")
    try:
        # 备份旧 stable（保留最近一次回滚点）
        if os.path.isdir(stable):
            shutil.rmtree(stable + ".bak", ignore_errors=True)
            shutil.copytree(stable, stable + ".bak")
        # next → 临时目录 → 原子切换
        tmp = os.path.join(_HTML_ROOT, "stable.new")
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(nxt, tmp)
        shutil.rmtree(stable, ignore_errors=True)
        os.rename(tmp, stable)
    except OSError as e:
        logger.error("release promote 失败: %s", e)
        raise HTTPException(status_code=500, detail=f"版本切换失败：{type(e).__name__}（旧版未受影响）")
    ver = _version_of("stable")
    _record("promote", ver, getattr(request.state, "username", "") or "")
    return {"ok": True, "stable": ver, "message": f"已放量版本 {ver}——全体用户下次访问生效"}


@router.post("/rollback")
def release_rollback(request: Request):
    """退回旧版：stable.bak 恢复（stable 未动时无事可做）"""
    _require_admin(request)
    stable = os.path.join(_HTML_ROOT, "stable")
    bak = os.path.join(_HTML_ROOT, "stable.bak")
    if not os.path.isdir(bak):
        raise HTTPException(status_code=400, detail="没有可回滚的备份（从未放量或备份缺失）")
    try:
        tmp = os.path.join(_HTML_ROOT, "stable.new")
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(bak, tmp)
        shutil.rmtree(stable, ignore_errors=True)
        os.rename(tmp, stable)
    except OSError as e:
        logger.error("release rollback 失败: %s", e)
        raise HTTPException(status_code=500, detail=f"回滚失败：{type(e).__name__}")
    ver = _version_of("stable")
    _record("rollback", ver, getattr(request.state, "username", "") or "")
    return {"ok": True, "stable": ver, "message": f"已退回版本 {ver}——全体用户下次访问生效"}
