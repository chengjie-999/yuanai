# -*- coding: utf-8 -*-
"""工作台文件浏览器端点（T26，2026-11-23）：网页 CC 窗口 → 本机工作台三区。

数据在本机 → WS 通道：JWT 用户 → 设备绑定找 Agent 连接 → workspace_request
→ Agent 端 agent/workspace.py 处理 → workspace_response 配对回传。
离线人话提示；15s 超时兜底。
"""
import asyncio
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from api.v1.agent.router import (get_agent, get_pending_queue, cleanup_pending,
                                 _get_bound_agent_id)
from api.v1.agent import jobs

router = APIRouter(prefix="/api/v1/agent/workspace", tags=["agent-workspace"])

_TIMEOUT_S = 15


class WorkspaceCall(BaseModel):
    op: str = "info"      # info/tree/file/git/dir_tree/set_dir/pick_dir
    payload: dict = {}


@router.post("/call")
async def workspace_call(request: Request, body: WorkspaceCall):
    """统一调用入口：op 见 agent/workspace.py handle_workspace_request
    （T61 双协议：作业队列在线优先，WS 兜底）"""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    bound_id = _get_bound_agent_id(uid)
    if bound_id and jobs.is_job_online(bound_id):
        res = await jobs.agent_rpc(
            bound_id, "workspace_request",
            {"op": body.op, "payload": body.payload or {}},
            _TIMEOUT_S, {"ok": False, "detail": "本机 Agent 不在线"})
        if not isinstance(res, dict) or not res.get("ok"):
            detail = res.get("detail") if isinstance(res, dict) else "本机处理失败"
            raise HTTPException(status_code=502, detail=detail or "本机处理失败")
        return res
    ws = get_agent(uid)
    if ws is None:
        raise HTTPException(status_code=503,
                            detail="本机 Agent 不在线——请确认电脑开机且小元AI Agent 运行中")
    rid = f"ws-{uuid.uuid4().hex}"
    queue = get_pending_queue(rid)
    try:
        await ws.send_json({"type": "workspace_request", "request_id": rid,
                            "op": body.op, "payload": body.payload or {}})
        try:
            event = await asyncio.wait_for(queue.get(), timeout=_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise HTTPException(status_code=504,
                                detail="本机响应超时——请确认小元AI Agent 运行正常（托盘菜单「检查更新」）")
        result = event.get("result") or {}
        if not result.get("ok"):
            raise HTTPException(status_code=502, detail=result.get("detail", "本机处理失败"))
        return result
    finally:
        cleanup_pending(rid)
