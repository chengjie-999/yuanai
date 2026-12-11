# -*- coding: utf-8 -*-
"""版本发布（T28 灰度发布，2026-11-28 用户立项）——管理员先行验收后放量。

服务器前端双目录：stable（全体用户）/ next（待验收新版）。
- GET  /admin/release        当前状态（stable/next 版本号 + 发布历史）
- POST /admin/release/promote  验收通过：next → stable（先备份 stable.bak，天然回滚）
- POST /admin/release/rollback 退回旧版：stable.bak 恢复

历史落 models.json `_release`（列表，新在前）；目录操作经共享卷 .ops 命令
通道由前端容器入口脚本执行（2026-11-28 修复——文件在哪个容器由哪个容器
操作）。版本号来自各目录 version.json（构建注入）。
"""
import json
import logging
import os

from fastapi import APIRouter, HTTPException, Request

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/release", tags=["admin-release"])  # 聚合到 admin（/api/v1/admin）

_HTML_ROOT = os.getenv("FRONTEND_HTML_ROOT", "/usr/share/nginx/html")


def _require_admin(request: Request):
    from api.v1.middleware import require_admin
    require_admin(request)


def _meta_of(sub: str) -> tuple:
    """读目录下 version.json 的 (version, tag)；缺失返回 ('未知', '')。
    T63（2026-12-11）：tag 由构建时取 docs/acceptance/ 最新批次文件名注入——
    「已验收」判定与验收文档分版本靠它对齐。"""
    try:
        with open(os.path.join(_HTML_ROOT, sub, "version.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
            return str(data.get("version", "未知")), str(data.get("tag") or "")
    except Exception:
        return "未知", ""


def _version_of(sub: str) -> str:
    return _meta_of(sub)[0]


def _history() -> list:
    from api.v1.models_file import read_models_file
    h = read_models_file().get("_release") or []
    return h if isinstance(h, list) else []


def _dispatch_ops(name: str, script: str, timeout: float = 20.0):
    """把文件操作脚本写入共享卷 .ops——前端容器入口脚本的 watcher 每 1s
    轮询执行（T28 修复 2026-11-28：文件在哪个容器由哪个容器操作，后端跨
    容器不能直接 shutil——初版 promote/rollback 在后端容器操作前端目录，
    目录不存在必失败）；同步轮询 .done 取退出码，超时 500。"""
    import time
    ops_dir = os.path.join(_HTML_ROOT, ".ops")
    try:
        os.makedirs(ops_dir, exist_ok=True)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"无法创建 ops 目录：{e}")
    path = os.path.join(ops_dir, f"{name}-{int(time.time() * 1000)}.sh")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(script)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"无法写入 ops 脚本：{e}")
    deadline = time.time() + timeout
    done = path + ".done"
    while time.time() < deadline:
        if os.path.isfile(done):
            try:
                with open(done, "r", encoding="utf-8") as f:
                    rc = int(f.read().strip() or "0")
            except Exception:
                rc = 1
            out = ""
            try:
                with open(path + ".out", "r", encoding="utf-8") as f:
                    out = f.read()[-500:]
            except Exception:
                pass
            for p in (path, done, path + ".out"):
                try:
                    os.remove(p)
                except OSError:
                    pass
            return rc, out
        time.sleep(0.5)
    raise HTTPException(status_code=500,
                        detail="前端容器未响应（ops 指令 20 秒未执行）")


def _record(action: str, version: str, username: str, tag: str = "") -> None:
    """发布历史落 models.json _release（新在前，上限 20 条）"""
    from yuanai_core.pure.beijing_time import beijing_now
    from api.v1.models_file import update_models_file
    entry = {"action": action, "version": version, "tag": tag,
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
    st_ver, st_tag = _meta_of("stable")
    nx_ver, nx_tag = _meta_of("next")
    return {"stable": st_ver, "stable_tag": st_tag,
            "next": nx_ver, "next_tag": nx_tag,
            "pending_review": st_ver != nx_ver,
            "history": _history()[:10]}


@router.post("/promote")
def release_promote(request: Request):
    """验收通过：next → stable（stable 先备份 .bak——回滚依据）。
    T28 修复（2026-11-28）：目录操作经共享卷 .ops 通道交给前端容器执行
    （原子切换语义不变：stable.new 建好 → 旧 stable 备份 .bak → 交换）。"""
    _require_admin(request)
    nxt = os.path.join(_HTML_ROOT, "next")
    if not os.path.isdir(nxt):
        raise HTTPException(status_code=400, detail="next 目录不存在（尚未部署新版本）")
    if _version_of("stable") == _version_of("next"):
        raise HTTPException(status_code=400, detail="stable 与 next 版本一致，无需放量")
    script = f"""#!/bin/sh
set -e
ROOT="{_HTML_ROOT.replace(chr(92), '/')}"
cd "$ROOT" || exit 1
[ -d next ] || exit 2
rm -rf stable.new
cp -r next stable.new
rm -rf stable.bak
[ -d stable ] && mv stable stable.bak
mv stable.new stable
"""
    rc, out = _dispatch_ops("promote", script)
    if rc != 0:
        logger.error("release promote ops 失败 rc=%s: %s", rc, out)
        raise HTTPException(status_code=500,
                            detail=f"版本切换失败（退出码 {rc}，旧版未受影响）：{out[-200:]}")
    ver, tag = _meta_of("stable")
    _record("promote", ver, getattr(request.state, "username", "") or "", tag)
    return {"ok": True, "stable": ver, "tag": tag,
            "message": f"已放量版本 {ver}——全体用户下次访问生效"}


@router.post("/rollback")
def release_rollback(request: Request):
    """退回旧版：stable.bak 恢复（T28 修复：经共享卷 .ops 通道前端容器执行）"""
    _require_admin(request)
    bak = os.path.join(_HTML_ROOT, "stable.bak")
    if not os.path.isdir(bak):
        raise HTTPException(status_code=400, detail="没有可回滚的备份（从未放量或备份缺失）")
    script = f"""#!/bin/sh
set -e
ROOT="{_HTML_ROOT.replace(chr(92), '/')}"
cd "$ROOT" || exit 1
[ -d stable.bak ] || exit 2
rm -rf stable.new
cp -r stable.bak stable.new
rm -rf stable
mv stable.new stable
"""
    rc, out = _dispatch_ops("rollback", script)
    if rc != 0:
        logger.error("release rollback ops 失败 rc=%s: %s", rc, out)
        raise HTTPException(status_code=500,
                            detail=f"回滚失败（退出码 {rc}）：{out[-200:]}")
    ver, tag = _meta_of("stable")
    _record("rollback", ver, getattr(request.state, "username", "") or "", tag)
    return {"ok": True, "stable": ver, "tag": tag,
            "message": f"已退回版本 {ver}——全体用户下次访问生效"}
