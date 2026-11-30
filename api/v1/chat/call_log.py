"""通话记录落库（T30 星型通话制 P0-1，2026-11-30；方案
plans/agent-relations-2026-11.md §5.2）

router._task_events 产出增强后的 task_event（含 task_id），本模块负责把
事件落进 agent_calls 表：working 事件建行、done/failed/cancelled 事件回写
终态（摘要/产物/耗时）。落库失败静默——记账绝不炸对话流。

口径：from_agent 恒为 orchestrator（云端统筹是核心，委派唯一发起方）；
goal 从工具参数 prompt 提取（通话卡标题）；时长=终态时间−开始时间
（beijing_now 墙钟）。
"""

import json
import logging

logger = logging.getLogger(__name__)


def _parse_args(args) -> dict:
    """tool_start/tool_end 的 args 是 JSON 字符串（schemas 截断 500 字符）。
    解析失败回退空 dict——落库链路绝不因脏参数抛错。"""
    if isinstance(args, dict):
        return args
    if isinstance(args, str) and args.strip():
        try:
            v = json.loads(args)
            if isinstance(v, dict):
                return v
        except Exception:
            pass
    return {}


def _goal_of(args) -> str:
    """通话卡标题：prompt/instruction/message/query 任一字段，取第一个非空；
    都取不到回空串（不落 dict repr，避免脏标题）。"""
    for key in ("prompt", "instruction", "message", "query"):
        v = args.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def record_task_event(te_data: dict, user_id: int, session_id: str,
                      request_id: str) -> "int | None":
    """task_event → agent_calls。working 建行；终态回写并返回通话时长秒数
    （用于 SSE 事件补 duration_seconds 字段）。无 user_id/无 task_id 跳过。"""
    if not user_id or not session_id or not isinstance(te_data, dict):
        return None
    status = te_data.get("status")
    task_id = str(te_data.get("task_id") or "")
    if not task_id:
        return None
    from db.session import get_db
    db = get_db()
    try:
        if status == "working":
            # P0-2：带 progress 的 working 事件是进度心跳 → 回写阶段/进度
            prog = te_data.get("progress")
            if isinstance(prog, dict):
                db.update_agent_call_progress(
                    task_id, str(te_data.get("phase") or ""),
                    int(prog.get("percent") or 0))
                return None
            args = _parse_args(te_data.get("args"))
            goal = _goal_of(args)
            envelope = json.dumps({"priority": "normal", "args": args},
                                  ensure_ascii=False)[:4000]
            db.start_agent_call(task_id, user_id, session_id, request_id,
                                str(te_data.get("agent") or ""), goal, envelope)
            return None
        if status in ("done", "failed", "cancelled"):
            dur = db.finish_agent_call(
                task_id, status,
                summary=str(te_data.get("summary") or "")[:2000],
                artifacts_json=json.dumps(te_data.get("artifacts") or {},
                                          ensure_ascii=False)[:4000]
                if te_data.get("artifacts") else "",
                error=str(te_data.get("error") or "")[:500])
            # P0-4（2026-11-30）：终态 → 主对话摘要卡（服务端异步注入，
            # 摘要/执行窗口引用/失败中断标记与旧前端摘要卡同构）；
            # P0-5 补通话时长/产物计数
            from api.v1.chat.exec_journal import write_call_note
            write_call_note(db, user_id, session_id, task_id,
                            str(te_data.get("agent") or ""),
                            str(te_data.get("win_sid") or ""),
                            str(te_data.get("summary") or ""),
                            error=str(te_data.get("error") or ""),
                            cancelled=(status == "cancelled"),
                            duration=dur,
                            artifacts=te_data.get("artifacts"))
            return dur
    except Exception:
        logger.warning("通话记录落库失败（不影响对话流）", exc_info=True)
        return None
    return None
