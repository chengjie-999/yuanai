# -*- coding: utf-8 -*-
"""项目工作台端点（T56，2026-12-09）：CC 窗口项目选择器数据源。

D1 项目注册表=云端 DB 权威（projects 表，迁移 0044）；机器侧只存「统一
工作台根目录」（cc_config.json projects_root）组合绝对路径。创建=云端建行
+ 本机 best-effort 建文件夹（ensure_project 幂等：mkdir + guard 三件套 +
项目 CLAUDE.md 模板 + git init——本机离线也建行，文件夹在首次切换/spawn
时惰性补齐）；切换=本机 set_project_dir 到项目目录（全局 cwd 跟随所选
项目，CC 窗口 cwd 条经既有 GET /agent/cwd 即刷新）。

守卫口径：列表/创建/更新=登录（纯云端数据，T55 起普通用户可用）；
切换=登录 + 设备绑定（机器执行类，同 /agent/cwd 口径）。
"""
import asyncio
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from api.v1.agent.router import (get_agent, get_pending_queue, cleanup_pending,
                                 _require_bound_agent, _get_bound_agent_id)
from api.v1.agent import jobs
from yuanai_core.pure.project_name import validate_project_name

router = APIRouter(prefix="/api/v1/agent/projects", tags=["agent-projects"])

_CREATE_TIMEOUT_S = 20   # 创建含 git init，比 cwd 的 8s 宽
_SWITCH_TIMEOUT_S = 20


class ProjectCreate(BaseModel):
    name: str
    description: str = ""


class ProjectUpdate(BaseModel):
    description: str = ""
    status: str = ""


def _normalize_snap(snap) -> dict:
    """作业协议 RPC 结果归一化（WS 路径由 _ws_project_call 归一）"""
    if not isinstance(snap, dict):
        return {"ok": False, "path": "", "detail": "本机返回异常"}
    return {"ok": bool(snap.get("ok")), "path": str(snap.get("path") or ""),
            "created": bool(snap.get("created")),
            "detail": str(snap.get("detail") or "")}


async def _ws_project_call(ws, msg: dict, timeout: float) -> dict:
    """创建/切换共用 WS 通道（pending 队列同 workspace/cwd 机制）。
    失败一律 {"ok": False, "path": "", "detail": 人话}——创建是 best-effort，
    文件夹可在本机首次 spawn 时惰性补齐；切换失败前端据 detail 提示。"""
    rid = f"proj-{uuid.uuid4().hex}"
    queue = get_pending_queue(rid)
    try:
        await ws.send_json(dict(msg, request_id=rid))
        try:
            event = await asyncio.wait_for(queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return {"ok": False, "path": "", "detail": "本机响应超时"}
        data = (event.get("data") or {}) if isinstance(event, dict) else {}
        if not isinstance(data, dict):
            return {"ok": False, "path": "", "detail": "本机返回异常"}
        return {"ok": bool(data.get("ok")), "path": str(data.get("path") or ""),
                "created": bool(data.get("created")),
                "detail": str(data.get("detail") or "")}
    finally:
        cleanup_pending(rid)


@router.get("")
async def list_projects(request: Request):
    """项目列表（默认只出 active，按创建倒序=最近项目在前）"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from db.session import get_db
    return {"projects": get_db().list_projects(uid)}


@router.post("")
async def create_project(request: Request, body: ProjectCreate):
    """创建项目：云端建行（权威注册表）+ 本机 best-effort 建文件夹。
    本机离线也成功（machine.ready=false + 人话提示——文件夹将在首次
    切换/CC 任务时自动补齐）。同名=幂等返回已有项目。"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    try:
        name = validate_project_name(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    from db.session import get_db
    r = get_db().create_project(uid, name, body.description or "")
    if not r.get("ok"):
        raise HTTPException(status_code=400, detail=r.get("detail", "创建失败"))
    project = r["project"]
    machine = {"ready": False, "path": "", "detail": ""}
    # T61 双协议：作业队列在线优先（新客户端），WS 兜底（老客户端）
    bound_id = _get_bound_agent_id(uid)
    if bound_id and jobs.is_job_online(bound_id):
        snap = await jobs.agent_rpc(
            bound_id, "create_project",
            {"project_id": int(project["id"]), "name": name},
            _CREATE_TIMEOUT_S,
            {"ok": False, "path": "", "created": False, "detail": "本机 Agent 离线"})
        snap = _normalize_snap(snap)
    else:
        ws = get_agent(uid)
        snap = None
        if ws is not None:
            snap = await _ws_project_call(
                ws, {"type": "create_project",
                     "project_id": int(project["id"]), "name": name},
                _CREATE_TIMEOUT_S)
    if snap is not None:
        if snap.get("ok"):
            machine = {"ready": True, "path": snap["path"],
                       "detail": "文件夹已就绪" if snap.get("created") else "复用已有文件夹"}
        else:
            machine = {"ready": False, "path": "",
                       "detail": f"本机初始化未完成：{snap['detail']}（首次使用项目时自动补齐）"}
    else:
        machine = {"ready": False, "path": "",
                   "detail": "本机 Agent 离线，首次使用项目时自动创建文件夹"}
    return {"project": project, "duplicate": r.get("duplicate", False),
            "machine": machine}


@router.post("/{pid}/switch")
async def switch_project(request: Request, pid: int):
    """切换当前项目：本机 set_project_dir 到该项目目录（全局 cwd 跟随；
    ensure_project 幂等兜底建文件夹）。登录 + 设备绑定守卫。"""
    agent_id = _require_bound_agent(request)
    from db.session import get_db
    uid = getattr(request.state, "user_id", None)
    project = get_db().get_project(pid, uid)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    if project["status"] != "active":
        raise HTTPException(status_code=400, detail="项目已归档，无法切换")
    # T61 双协议：作业队列在线优先（新客户端），WS 兜底（老客户端）
    if jobs.is_job_online(agent_id):
        snap = _normalize_snap(await jobs.agent_rpc(
            agent_id, "switch_project",
            {"project_id": int(project["id"]), "name": project["name"]},
            _SWITCH_TIMEOUT_S,
            {"ok": False, "path": "", "detail": "本机 Agent 离线"}))
    else:
        ws = get_agent(uid)
        if ws is None:
            raise HTTPException(status_code=503,
                                detail="本机 Agent 不在线——请确认电脑开机且小元AI Agent 运行中")
        snap = await _ws_project_call(
            ws, {"type": "switch_project",
                 "project_id": int(project["id"]), "name": project["name"]},
            _SWITCH_TIMEOUT_S)
    if not snap.get("ok"):
        detail = snap.get("detail") or "本机处理失败"
        raise HTTPException(status_code=502, detail=detail)
    return {"ok": True, "path": snap["path"], "detail": snap.get("detail") or ""}


@router.patch("/{pid}")
async def update_project(request: Request, pid: int, body: ProjectUpdate):
    """更新项目简介 / 归档（status=archived）。名称创建后不可改——
    机器文件夹名=项目名，改名需迁移文件夹（挂账）。"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from db.session import get_db
    r = get_db().update_project(pid, uid, description=body.description or "",
                                status=body.status or "")
    if not r.get("ok"):
        raise HTTPException(status_code=404, detail=r.get("detail", "项目不存在"))
    return {"project": r["project"]}
