"""执行窗口落库（T30 星型通话制 P0-3，2026-11-30；方案
plans/agent-relations-2026-11.md §5.3）

SSE 按 target 分流后，委派执行内容不再进主对话——本模块把一趟通话的执行
日志服务端直写执行窗口会话（agent_kind 会话），主对话只留任务卡。前端
persistSession 的「剥」保留为兜底（旧 Agent 版本/异常路径事件仍进主 SSE
时照常生效）。

幂等：消息 id 由 task_id 确定性推导（"i"+task_id=指令块 / "d"+task_id=
执行卡）——同一通话重复 flush 天然幂等（msg_id 存在即跳过）。落库失败
静默：记账绝不炸对话流。

P0-4 摘要制消费本模块返回值：summary（≤1500 字）+ artifacts（产物引用）
→ agent_calls.summary/artifacts_json → 通话卡与主对话摘要卡。
"""

import json
import logging

logger = logging.getLogger(__name__)

# 执行窗口会话标题与前端 AGENT_CONFIG 窗口标签一致（新建会话时用户可见）
_WIN_LABELS = {"claude": "Claude Code", "automation": "自动化 Agent"}

# 通话被流异常终止（停止生成/连接中断）时执行卡的占位结果
_CANCELLED_TEXT = "执行已中断（停止生成或连接中断）"


def _meta_content(meta: dict, content: str = "") -> str:
    """META 信封编码（与前端 encodeMsg 同一协议：\\x00META\\x00 + JSON + \\x00 + 正文）"""
    return f"\x00META\x00{json.dumps(meta, ensure_ascii=False)}\x00{content or ''}"


def find_or_create_exec_session(db, user_id: int, agent: str) -> str:
    """执行窗口会话：该 agent_kind 最新未删除会话；无则按窗口标签新建
    （与前端 persistSession 的 listSessions 取最新 + createSession 同口径）。"""
    from db.session import ChatSession
    with db.session() as s:
        row = (s.query(ChatSession)
               .filter(ChatSession.user_id == user_id,
                       ChatSession.agent_kind == agent,
                       ChatSession.deleted_at.is_(None))
               .order_by(ChatSession.id.desc()).first())
        if row:
            return row.session_id
    return db.create_session(_WIN_LABELS.get(agent, agent),
                             user_id=user_id, agent_kind=agent)["session_id"]


def _msg_exists(s, win_sid: str, msg_id: str) -> bool:
    from db.session import AIChat
    return s.query(AIChat.msg_id).filter(
        AIChat.session_id == win_sid, AIChat.msg_id == msg_id).first() is not None


def _last_user_turn(s, win_sid: str) -> int:
    from db.session import AIChat
    t = (s.query(AIChat.turn)
         .filter(AIChat.session_id == win_sid, AIChat.role == "user")
         .order_by(AIChat.id.desc()).first())
    return int(t[0] or 0) if t else 0


def _last_user_row(s, win_sid: str):
    from db.session import AIChat
    return (s.query(AIChat)
            .filter(AIChat.session_id == win_sid, AIChat.role == "user")
            .order_by(AIChat.id.desc()).first())


def _summary_of(result: str) -> str:
    """通话摘要（P0-4 摘要制）：v1 取结果文本前 1500 字（带截断标记）。"""
    result = (result or "").strip()
    if len(result) > 1500:
        return result[:1500] + "…"
    return result


def flush_call(db, user_id: int, journal: dict, user_prompt: str = "",
               user_images: list = ()) -> dict:
    """一趟通话的执行日志落执行窗口会话。journal 由 router._exec_event_route
    累积：{task_id, agent, tool, args, images[], dash_url, htmls[]} +
    收尾字段 {result, is_error, cancelled}。
    返回 {"win_sid", "summary", "artifacts"} 供 P0-4 摘要制落 agent_calls；
    任何失败返回 {}（静默——记账绝不炸对话流）。"""
    task_id = str(journal.get("task_id") or "")
    agent = str(journal.get("agent") or "")
    if not user_id or not task_id or agent not in _WIN_LABELS:
        return {}
    try:
        win_sid = find_or_create_exec_session(db, user_id, agent)
    except Exception:
        logger.warning("执行窗口会话解析失败", exc_info=True)
        return {}
    # 执行卡：卡片内容与前端流式组装同构（args 原始 JSON 串、result 全文）
    result = str(journal.get("result") or "")
    if journal.get("cancelled") and not result:
        result = _CANCELLED_TEXT
    meta = {"s": agent, "t": [{
        "name": str(journal.get("tool") or ""),
        "status": "error" if (journal.get("is_error") or journal.get("cancelled")) else "done",
        **({"args": journal["args"]} if journal.get("args") else {}),
        "result": result,
    }]}
    if journal.get("dash_url"):
        meta["p"] = journal["dash_url"]
    if journal.get("htmls"):
        meta["h"] = list(journal["htmls"])
    from api.v1.chat.router import _build_ai_chat  # 延迟导入避免循环依赖
    try:
        with db.session() as s:
            rows = []
            last_user = _last_user_row(s, win_sid)
            # 指令块：本轮用户原话副本。去重口径=会话最近一条 user 行同内容即
            # 跳过（一轮内多趟通话/相邻轮同指令都不重复追加——与前端
            # persistSession 每批一次的语义对齐）
            write_instruction = bool(user_prompt and user_prompt.strip()) \
                and not (last_user and last_user.content == user_prompt)
            turn = _last_user_turn(s, win_sid) + (1 if write_instruction else 0)
            if write_instruction and not _msg_exists(s, win_sid, "i" + task_id):
                rows.append(_build_ai_chat(win_sid, {
                    "role": "user", "content": user_prompt, "sender": "user",
                    "turn": turn, "msg_id": "i" + task_id,
                    "images": list(user_images or []),
                }))
            if not _msg_exists(s, win_sid, "d" + task_id):
                rows.append(_build_ai_chat(win_sid, {
                    "role": "assistant", "content": _meta_content(meta),
                    "sender": agent, "turn": turn, "msg_id": "d" + task_id,
                    "images": list(journal.get("images") or []),
                }))
            if rows:
                s.add_all(rows)
                s.commit()
        from db.cache import clear_chat_cache
        clear_chat_cache(win_sid)
        return {
            "win_sid": win_sid,
            "summary": _summary_of(result),
            "artifacts": {
                "images": list(journal.get("images") or []),
                "dashboard": journal.get("dash_url") or "",
                "htmls": list(journal.get("htmls") or []),
            },
        }
    except Exception:
        logger.warning("执行窗口落库失败（不影响对话流）", exc_info=True)
        return {}


def write_call_note(db, user_id: int, session_id: str, task_id: str,
                    agent: str, win_sid: str, summary: str, error: str = "",
                    cancelled: bool = False, duration: "int | None" = None,
                    artifacts: "dict | None" = None) -> None:
    """终态通话 → 主对话摘要卡（T30 P0-4 服务端异步注入主对话：跨端/刷新
    可见，与旧前端 persistSession 摘要卡同构——摘要 + 执行窗口引用 +
    失败/中断标记；P0-5 补通话时长与产物计数）。幂等：msg_id = "n"+task_id；
    失败静默（记账不炸对话流）。"""
    if not user_id or not session_id or not task_id or agent not in _WIN_LABELS:
        return
    text = (summary or "").strip() or "（无文本输出，详见执行窗口）"
    meta = {"ty": "note"}
    if win_sid:
        meta["w"] = win_sid
        meta["wk"] = agent
    if error:
        meta["e"] = str(error)[:200]
    if cancelled:
        meta["sp"] = 1
    # P0-5：窗口引用补通话时长/产物计数（「通话 X 秒 · 产物 N 件」——
    # 主对话只留进度与时长，细节在执行窗口）
    extra = []
    if duration:
        extra.append(f"通话 {int(duration)} 秒")
    arts = artifacts or {}
    n_art = (len(arts.get("images") or [])
             + (1 if arts.get("dashboard") else 0)
             + len(arts.get("htmls") or []))
    if n_art:
        extra.append(f"产物 {n_art} 件")
    foot = _WIN_LABELS[agent] + " 窗口"
    if extra:
        foot += "（" + " · ".join(extra) + "）"
    content = _meta_content(
        meta, f"{text}\n\n— 完整执行过程与结果见 {foot}")
    try:
        from api.v1.chat.router import _build_ai_chat  # 延迟导入避免循环依赖
        with db.session() as s:
            if _msg_exists(s, session_id, "n" + task_id):
                return
            s.add(_build_ai_chat(session_id, {
                "role": "assistant", "content": content,
                "sender": "orchestrator", "type": "note",
                "turn": _last_user_turn(s, session_id) + 1,
                "msg_id": "n" + task_id,
            }))
            s.commit()
        from db.cache import clear_chat_cache
        clear_chat_cache(session_id)
    except Exception:
        logger.warning("主对话摘要卡写入失败（不影响对话流）", exc_info=True)
