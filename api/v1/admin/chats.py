"""后台管理 — 用户对话管理（T53 2026-12-09）：全站会话分类查看（反馈/普通）、
点开看完整对话、管理员回复。回复以 admin 身份写入会话尾部（assistant 角色 +
sender=admin），用户侧与 AI 对话同形态可见——整体复用既有聊天链路，不另建通道。"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
import logging
import uuid

from db.session import get_db
from api.v1.middleware import require_admin

logger = logging.getLogger(__name__)

router = APIRouter(tags=["admin"])  # 无 prefix：由主 router 统一加 /admin

# 工具输出截断纪律（docs/lessons.md #3）：回传/落库都设上限
_MSG_MAX = 4000          # 单条消息回传截断
_SESSION_LIMIT = 200     # 会话列表上限
_MSGS_LIMIT = 500        # 单会话消息回传上限


class ReplyRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000, description="回复内容")


@router.get("/chat/sessions")
async def list_chat_sessions(request: Request, kind: str = "", q: str = ""):
    """全站会话列表（管理员查看用户对话内容的入口）。
    kind=feedback 反馈会话 / chat 普通对话 / violation 违规会话（T54：含 AI 自动
    审核工单）/ 空=两类都含（执行窗口日志不在此列）。q=按用户名模糊搜索。"""
    require_admin(request)
    db = get_db()
    from db.session import ChatSession, User, AIChat, AIReport
    from sqlalchemy import func as _func
    with db.session() as sess:
        base = (sess.query(ChatSession, User)
                .outerjoin(User, User.id == ChatSession.user_id)
                .filter(ChatSession.deleted_at.is_(None)))
        if kind == "feedback":
            base = base.filter(ChatSession.agent_kind == "feedback")
        elif kind == "chat":
            base = base.filter(ChatSession.agent_kind == "chat")
        elif kind == "violation":
            # T54（2026-12-09）：含 AI 自动审核工单的会话（去重）
            base = (base.join(AIReport, AIReport.session_id == ChatSession.session_id)
                    .filter(AIReport.source == "auto_mod", AIReport.level > 0)
                    .distinct())
        else:
            base = base.filter(ChatSession.agent_kind.in_(("chat", "feedback")))
        qs = (q or "").strip()
        if qs:
            # %/_ 转义防 LIKE 通配误配（2026-12-12 审查修复，与 backlink_notes 同口径）
            esc = qs.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            base = base.filter(User.username.like(f"%{esc}%", escape="\\"))
        rows = base.order_by(ChatSession.update_time.desc()).limit(_SESSION_LIMIT).all()
        sids = [cs.session_id for cs, _ in rows]
        msg_counts = dict(
            sess.query(AIChat.session_id, _func.count(AIChat.id))
            .filter(AIChat.session_id.in_(sids))
            .group_by(AIChat.session_id).all()
        ) if sids else {}
        return [{
            "session_id": cs.session_id,
            "title": cs.title,
            "agent_kind": cs.agent_kind or "chat",
            "user_id": cs.user_id or 0,
            "username": u.username if u else "游客",
            "display_name": (u.display_name or "") if u else "",
            "msg_count": int(msg_counts.get(cs.session_id, 0)),
            "update_time": str(cs.update_time)[:16] if cs.update_time else "",
        } for cs, u in rows]


@router.get("/chat/sessions/{session_id}")
async def get_chat_session(session_id: str, request: Request):
    """会话完整消息——管理员点击查看完整对话内容（截断纪律：单条 4000 字）。"""
    require_admin(request)
    db = get_db()
    from db.session import AIChat
    with db.session() as sess:
        rows = (sess.query(AIChat)
                .filter(AIChat.session_id == session_id)
                .order_by(AIChat.id).limit(_MSGS_LIMIT).all())
        return [{
            "id": m.id,
            "role": m.role,
            "sender": m.sender or "",
            "content": (m.content or "")[:_MSG_MAX],
            "create_time": str(m.create_time)[:16] if m.create_time else "",
        } for m in rows]


@router.post("/chat/sessions/{session_id}/reply")
async def reply_chat_session(session_id: str, req: ReplyRequest, request: Request):
    """管理员回复：写入会话尾部（assistant 角色 + sender=admin 标识）——
    用户下次打开该会话即可看到；会话 update_time 刷新浮到列表顶部。"""
    require_admin(request)
    db = get_db()
    from db.session import ChatSession, AIChat
    from sqlalchemy import func as _func
    with db.session() as sess:
        cs = sess.query(ChatSession).filter_by(session_id=session_id).first()
        if not cs:
            raise HTTPException(status_code=404, detail="会话不存在")
        max_turn = sess.query(_func.max(AIChat.turn)).filter(
            AIChat.session_id == session_id).scalar() or 0
        sess.add(AIChat(
            session_id=session_id, role="assistant", content=req.content,
            sender="admin", turn=(max_turn or 0) + 1, type="chat", aigc=1,
            msg_id=uuid.uuid4().hex,
        ))
        sess.query(ChatSession).filter_by(session_id=session_id).update(
            {"update_time": _func.now()})
        sess.commit()
    try:
        from db.cache import clear_chat_cache
        clear_chat_cache(session_id)
    except Exception:
        pass
    return {"ok": True, "message": "回复已发送"}
