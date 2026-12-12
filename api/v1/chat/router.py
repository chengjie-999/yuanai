import json
import os
import re
import time
import uuid
import base64
import asyncio
import html as _html
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import StreamingResponse, FileResponse
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, Field
from utils.data_path import root_path

from api.v1.models import ChatRequest, SaveMessagesRequest
from yuanai_core.core.lc import get_llm
from yuanai_core.core.chat import build_input_messages, stream_agent_events
from yuanai_core.rag import current_user_id, current_session_id
from yuanai_core.tools import all_tools

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])

_SAFE_ERROR = "请求处理失败，请稍后重试"


# P1-6（2026-11-09）：CC 读自家分享链接——检测消息中 cjyuanai.cn 或相对路径的
# /api/v1/share/{sid} 链接，云端读自家静态分享页剥标签注入纯文本（标注已展开）。
# CC 零新增联网能力（curl/WebFetch 全禁，cc_search 只管搜索，读自家公开页
# 不应被联网收口误伤）；只读自家文件，安全面零新增。
_SHARE_LINK_PATTERNS = [
    re.compile(r"https?://[^\s\"'<>]*cjyuanai\.cn/api/v1/share/([0-9a-zA-Z\-]{8,64})"),
    re.compile(r"(?<![\w/-])/api/v1/share/([0-9a-zA-Z\-]{8,64})"),
]
_SHARE_EXPAND_MAX = 12000  # 注入正文截断上限（工具输出截断纪律）


def _expand_share_links(prompt: str) -> str:
    """展开自家分享链接为纯文本注入；未分享/已取消的链接附人话提示"""
    from api.v1.chat.share import _share_path
    expanded_ids: "set[str]" = set()
    unreadable: "set[str]" = set()

    def _load(sid: str) -> str:
        path = _share_path(sid)
        if not os.path.isfile(path):
            unreadable.add(sid)
            return ""
        try:
            with open(path, "r", encoding="utf-8") as f:
                page = f.read()
            body = re.sub(r"<style.*?</style>", "", page, flags=re.S)
            body = re.sub(r"<[^>]+>", " ", body)
            body = _html.unescape(body)
            body = re.sub(r"[ \t]+", " ", body)
            text = re.sub(r"\n\s*\n+", "\n", body).strip()
            if len(text) > _SHARE_EXPAND_MAX:
                text = text[:_SHARE_EXPAND_MAX] + "…（内容过长已截断）"
            return text
        except Exception:
            return ""

    def _expand(m: "re.Match") -> str:
        sid = m.group(1)
        if sid in expanded_ids:
            return m.group(0)
        expanded_ids.add(sid)
        text = _load(sid)
        if not text:
            return m.group(0)
        return m.group(0) + f"\n\n【分享内容已展开（{sid}），直接引用其内容作答】\n{text}"

    out = prompt
    for pat in _SHARE_LINK_PATTERNS:
        out = pat.sub(_expand, out)
    if unreadable:
        out += "\n\n【提示】以下分享链接无法读取（未分享或已取消）：" + "、".join(sorted(unreadable))
    return out


def _sse(obj) -> str:
    """SSE 事件序列化（2026-10-26 B4 修复）：网关流脏字节会产生孤立 surrogate——
    json.dumps(ensure_ascii=False) 生成的字符串含 surrogate 时，uvicorn 按 utf-8
    写响应抛 UnicodeEncodeError，流当场中断 = 回复中途截断（真机已复现脏字节
    存在，终端侧同因曾致 SDK 序列化崩溃）。序列化前递归清洗。"""
    def _clean(v):
        if isinstance(v, str):
            return v.encode("utf-8", errors="replace").decode("utf-8")
        if isinstance(v, list):
            return [_clean(x) for x in v]
        if isinstance(v, dict):
            return {k: _clean(x) for k, x in v.items()}
        return v
    return json.dumps(_clean(obj), ensure_ascii=False)


def _gate_audit(user_id, mark: str, data: dict) -> None:
    """V1-2 审批分层审计：L2 ask / L2 denied / L3 blocked 落盘（data/logs/tool_gate.log）。
    失败静默——审计不得影响主链路。"""
    try:
        from yuanai_core.pure.beijing_time import beijing_now
        line = (f"{beijing_now().strftime('%Y-%m-%d %H:%M:%S')} user={user_id or 0} "
                f"{mark} tool={data.get('tool_name') or data.get('name', '')} "
                f"decision={data.get('decision_id', '')} args={str(data.get('args', ''))[:300]}")
        log_path = os.path.join(root_path(), "data", "logs", "tool_gate.log")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
_CHAT_IMG_DIR = os.path.join(root_path(), "data", "chat_images")

# T56 C6（2026-12-09）：安装说明书检索式注入——用户问题命中「小元AI 本地终端
# 安装/环境」关键词时，把 terminal-guide 一步安装段完整注入（单事实源=仓库文件，
# mtime 缓存；失败静默回落，绝不拖垮对话流）
_TERMINAL_GUIDE_PATH = os.path.join(root_path(), "docs", "terminal-guide.md")
_GUIDE_CACHE: dict = {"sig": None, "text": ""}
_GUIDE_SNIPPET_START = "## 1. 一步安装"
_GUIDE_SNIPPET_END = "## 2. 项目工作台"


def _install_guide_snippet(prompt: str) -> str:
    """命中关键词 → 返回说明书「一步安装」段全文；未命中/读失败返回空串"""
    text = (prompt or "").lower()
    # T57（2026-12-09）窄化：wants 只保留安装/环境/配置——「怎么/如何/一步」
    # 太宽泛，「小元怎么用」「如何学英语」这类闲聊会把安装段灌进普通对话
    #（用户反馈「随便聊天都主推本地」）
    wants = any(k in text for k in ("安装", "环境", "配置"))
    product = any(k in text for k in ("claude code", "本地终端", "cc 终端", "小元", "yuan", "本地 agent"))
    if not (product and wants):
        return ""
    try:
        st = os.stat(_TERMINAL_GUIDE_PATH)
        sig = (st.st_size, st.st_mtime_ns)
        if _GUIDE_CACHE["sig"] != sig:
            content = open(_TERMINAL_GUIDE_PATH, "r", encoding="utf-8").read()
            start = content.find(_GUIDE_SNIPPET_START)
            end = content.find(_GUIDE_SNIPPET_END)
            if 0 <= start < end:
                content = content[start:end].strip()
            _GUIDE_CACHE["sig"] = sig
            _GUIDE_CACHE["text"] = content
    except Exception:
        return ""
    return _GUIDE_CACHE["text"]


def _install_guide_injection(prompt: str, user_id: int | None = None) -> str:
    snippet = _install_guide_snippet(prompt)
    if not snippet:
        return ""
    # T57（2026-12-09 用户拍板「检测用户有没有本地，不要用户有了还给他安装包」）：
    # 已绑定设备（已安装）→ 不推安装步骤，改注入「已装提示」
    bound = False
    if user_id:
        try:
            from api.v1.agent.router import _get_bound_agent_id
            bound = bool(_get_bound_agent_id(user_id))
        except Exception:
            pass
    if bound:
        return ("\n\n【用户问题涉及小元AI 本地终端——该用户已安装并绑定本地终端"
                "（可能未启动）。不要输出安装步骤；直接告知「你已安装，启动电脑上的"
                "小元AI Agent 即可使用」。】")
    return ("\n\n【用户问题涉及小元AI 本地终端安装/环境——以下为官方说明书「一步安装」段，"
            "请以它为准完整呈现安装步骤，不要凭印象编造】\n" + snippet)


# 云端直连（本地 Agent 离线）专用系统提示——整段重写、去委派化。
# 教训（2026-10-12）：若沿用前端原提示（含「你可以委派的Agent：delegate_to_xxx」），
# 那些工具只存在于本地 Agent 进程，云端回退里不存在——模型会反复发起不存在的
# 工具调用（同一工具名连续多次），且简单任务也先计划委派。
# T57（2026-12-09 用户拍板「云端才是核心」）：去掉「本地智能体离线」标注——云端
# 即主身份；本地终端只在用户需要本地能力时按需提及（口径见 _local_install_note），
# 其余情况不提本地终端、不主动推销安装。
_OFFLINE_SYSTEM_PROMPT = (
    "你是小元AI助手，在云端直接为用户服务。"
    "数据分析/数据采集/自动化等本地终端能力：用户明确需要时说明「该能力需要"
    "电脑上的小元AI 本地终端」，并按【本地终端安装状态】的口径回应；"
    "其余情况不提本地终端。不要提及「委派」，不要调用任何 delegate 工具；"
    "简单任务直接完成，不要计划委派。\n"
    "多步骤组合任务（如「先抓取数据再做统计分析」）：用 create_plan 工具"
    "把任务拆成 1-8 步草稿计划（每步写清 skill 和意图，信息不足先问用户），"
    "建好后向用户复述步骤并说明「说『执行』才会开始」；用户明确说执行时"
    "再调用 execute_plan。不要用文字代替计划，不要自行开始执行。\n"
    "工具使用：优先使用系统提供的工具（search_web 联网搜索 query 核心短语分词；"
    "get_user_memory 读记忆、remember_user_info 记用户信息；"
    "retrieve_planet_knowledge 查知识星球等）——可用工具清单以系统下发的为准；"
    "需要工具时直接静默调用，调用前不要输出正文草稿（中间轮次的正文会被丢弃，"
    "用户看不到）——所有结论与图表留到最终回复统一输出。\n"
    "群聊说话人协议：历史消息中带【xx Agent】前缀或其他智能体身份的内容不是你说的，"
    "不要复述、冒充或替其他智能体总结。\n"
    "工作原则：直接用工具处理用户请求，回复文字务必简短——先结论后要点、默认"
    "两三段以内，搜索/工具结果不要大段复述只给结论与来源；工具不可用时直接说明原因；"
    "任务完成或对话结束时，用自然语言简短总结本次完成了什么（几句话要点）；"
    "数据对比、统计结果必须用图表直观表达（```html / ```svg / ```mermaid），"
    "不要输出 markdown 表格堆数字；"
    "回答结尾必须使用句号等完整标点收尾，不要戛然而止（用户会误以为回复被截断）。"
)


def _local_install_note(user_id: int | None) -> str:
    """T57（2026-12-09 用户拍板「检测用户有没有本地，不要有了还给他安装包」）：
    云端兜底提示的动态段——已绑定设备（已安装）→ 引导启动；未安装 → 仅按需
    一句话引导，不推销。任何异常返回空串，绝不拖垮对话流。"""
    if not user_id:
        return ""
    try:
        from api.v1.agent.router import _get_bound_agent_id
        if _get_bound_agent_id(user_id):
            return ("\n\n【本地终端安装状态】该用户已安装并绑定小元AI 本地终端"
                    "（可能未启动）——用户需要本地能力时说「启动电脑上的小元AI Agent"
                    " 后即可使用」，绝不给已装用户推荐下载安装。")
        return ("\n\n【本地终端安装状态】该用户尚未安装小元AI 本地终端——"
                "仅在用户确实需要本地能力（分析脚本/浏览器自动化/本机代码执行等）时"
                "一句话说明「该能力需要电脑上的小元AI 本地终端，可在官网下载」，"
                "其余情况不提本地终端。")
    except Exception:
        return ""

# 娱乐模式提示（E1，2026-10-21）：纯云端陪伴式对话——人设活泼、引导联网搜索、
# 不碰计划工具与本地 Agent 能力；身份卡 docs/agents/entertainment.md 单一事实源
_ENTERTAINMENT_SYSTEM_PROMPT = (
    "你是小元AI的娱乐模式（纯云端智能体），主打轻松有趣、有陪伴感的对话体验。"
    "联网搜索：用户问资讯/热点/新鲜事时，主动用 search_web 搜索最新内容再回答"
    "（query 用核心短语分词；摘要通常已足够回答，不必逐条抓取），展示来源域名；"
    "搜索时直接调用工具，调用前不要输出正文草稿，结论留到搜索完成后统一回复。\n"
    "用户记忆：可用 get_user_memory 读取、remember_user_info 记住用户偏好，"
    "让对话有连续感和专属感（自然流露，不暴露记忆机制的存在）。\n"
    "工作原则：回复简洁口语化、有情绪有态度，不搞表格化汇报；"
    "群聊说话人协议：历史消息中其他智能体身份的内容不是你说的，不要复述、冒充或替他人总结。"
    "回答结尾必须使用句号等完整标点收尾，不要戛然而止（用户会误以为回复被截断）。"
)


# 能力边界身份卡（docs/agents/cloud_fallback.md，单一事实源）：
# 云端回退智能体知道自己没有委派/脚本能力，不去发起注定失败的工具调用
try:
    from yuanai_core.agent_docs import agent_doc as _agent_doc
    _CC = _agent_doc("cloud_fallback")
    if _CC:
        _OFFLINE_SYSTEM_PROMPT += "\n\n" + _CC
    _ENT = _agent_doc("entertainment")
    if _ENT:
        _ENTERTAINMENT_SYSTEM_PROMPT += "\n\n" + _ENT
except Exception:
    pass

# T37 C3（2026-12-04）：项目说明书（docs/agents/project-overview.md，≤800 字
# 单一事实源，随大方向变化同步更新）——云端主对话系统提示挂载该卡，
# 用户问「你能干什么/项目是什么」直接可答（/stream 回退同用）
try:
    from yuanai_core.agent_docs import agent_doc as _agent_doc
    _OVERVIEW = _agent_doc("project-overview")
    if _OVERVIEW:
        _OFFLINE_SYSTEM_PROMPT += "\n\n" + _OVERVIEW
except Exception:
    _OVERVIEW = ""


def _save_chat_image(session_id: str, data_url: str) -> str:
    """将 base64 data URL 保存为文件，返回访问 URL。非 base64 原样返回。

    任何异常都不上抛（2026-11-04 事故）：曾因 `re.fullmatch` 在 try 外且
    本模块缺 import re——NameError 直穿 /chat/save 的「先删全量再重建」，
    整会话消息全部丢失。图片保存失败只降级为原样返回。
    """
    if not data_url.startswith("data:"):
        return data_url  # 已经是文件 URL，跳过重复保存
    try:
        # 路径穿越防护（2026-10-19）：session_id 必须是 UUID 形态，否则不落盘
        if not re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}", session_id or ""):
            return data_url
        header, b64 = data_url.split(",", 1)
        ext = "png"
        if "image/jpeg" in header:
            ext = "jpg"
        elif "image/png" in header:
            ext = "png"
        elif "image/gif" in header:
            ext = "gif"
        elif "image/webp" in header:
            ext = "webp"
        img_bytes = base64.b64decode(b64)
        sid_dir = os.path.join(_CHAT_IMG_DIR, session_id)
        os.makedirs(sid_dir, exist_ok=True)
        fname = f"{uuid.uuid4().hex[:12]}.{ext}"
        fpath = os.path.join(sid_dir, fname)
        with open(fpath, "wb") as f:
            f.write(img_bytes)
        return f"/api/v1/chat/image/{session_id}/{fname}"
    except Exception:
        logger.warning("聊天图片保存失败", exc_info=True)
        return data_url


@router.post("/main-session")
async def ensure_main_session(request: Request):
    """取/建当前用户的置顶主对话（豆包式；每用户一条）"""
    user_id = _get_user_id(request)
    if not user_id:
        raise HTTPException(status_code=401, detail="未登录")
    return _get_db().ensure_main_session(user_id)


@router.get("/image/{session_id}/{filename}")
async def serve_chat_image(session_id: str, filename: str):
    """提供聊天图片（文件名含 UUID 永久有效，缓存 1 年）"""
    base_dir = os.path.realpath(_CHAT_IMG_DIR)
    file_path = os.path.normpath(os.path.join(base_dir, session_id, filename))
    if not file_path.startswith(base_dir + os.sep) or not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(file_path, headers={
        "Cache-Control": "private, max-age=31536000, immutable",
    })


class ReportRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    message_index: int = Field(0, ge=0)
    reason: str = Field(..., min_length=1, max_length=500)


@router.post("/report")
async def report_message(req: ReportRequest, request: Request):
    """C7 举报工单（2026-10-29，生成式AI办法第 15 条）：用户举报某条消息，
    落工单待管理员处理。会话归属校验防越权举报。"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, req.session_id, user_id)
        # 取被举报消息内容预览（消息数组按 session 读）
        preview = ""
        try:
            msgs = db.get_chats(req.session_id)
            if 0 <= req.message_index < len(msgs):
                c = msgs[req.message_index].get("content") or ""
                # 剥 META 前缀
                if isinstance(c, str) and c.startswith("\x00META\x00"):
                    end = c.find("\x00", 6)
                    if end > 6:
                        c = c[end + 1:]
                preview = c[:300]
        except Exception:
            pass
        rid = db.add_report(user_id, req.session_id, req.message_index,
                            req.reason, preview)
        return {"ok": True, "report_id": rid}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("举报提交失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


class MessagesRequest(BaseModel):
    session_id: str = Field(..., min_length=1, description="会话 ID")


class FeedbackRequest(BaseModel):
    session_id: str = Field(..., min_length=1, description="会话 ID")
    message_index: int = Field(..., ge=0, description="消息下标（0 起，与前端数组一致；旧客户端定位键）")
    # #30（2026-11-14）：按消息 id 定位（消息增删后下标错位的根治）；
    # 可选——不传时回落 message_index 兼容路径
    message_id: Optional[str] = Field(None, description="消息 msg_id（优先按 id 定位）")
    liked: Optional[bool] = Field(None, description="点赞（true=赞，false=取消；与 disliked 互斥）")
    disliked: Optional[bool] = Field(None, description="点踩（true=踩，false=取消；与 liked 互斥）")




from api.v1.db_helpers import get_db as _get_db, verify_session_owner as _verify_session_owner
from api.v1.middleware import get_user_id as _get_user_id


async def _bridge_sse(queue: asyncio.Queue, request_id: str, user_id: int = 0,
                      prefix_events: list = None, session_id: str = "",
                      user_prompt: str = "",
                      user_images: list = ()):
    """Agent 事件队列 → SSE 流（300s 超时按每次事件重置；done/error 终止）
    B1-12：客户端中断（停止生成/关页）→ 通知本地 Agent 终止脚本子进程
    prefix_events：首个 SSE 事件前插入（mode_event / backend_event，N3）
    session_id：C6 输出侧审核（done 前对全文审核，命中先发警告事件）
    user_prompt/user_images：本轮用户原话（T30 P0-3 执行窗口指令块）
    T33-C4（2026-12-03）：追问预测不再 done 前串行调用（最长 12s 拖住 loading），
    改由前端 done 后异步拉 GET /chat/followups/{session_id}。"""
    from api.v1.agent.router import cleanup_pending
    full_text = []   # C6：输出全文缓冲
    open_delegates = {}  # T30 通话记录（2026-11-30）：agent → task_id 在飞通话（异常终止 → cancelled）
    journals = {}  # T30 P0-3：agent → 在飞通话执行日志（tool_start 捕获、tool_end flush 执行窗口）
    try:
        for _pe in (prefix_events or []):
            if _pe:
                yield f"data: {_sse(_pe)}\n\n"
        # T64（2026-12-11 生产故障）：30s 粒度心跳注释帧——CC 长思考静默期
        # 超过 nginx proxy_read_timeout 300s 会断流（前端报「服务端提前结束」），
        # 心跳帧保持连接有数据流动；累计 10 次（300s）无事件才是真超时。
        # SSE 注释帧以 ":" 开头，前端按 `line.startsWith('data: ')` 解析自然跳过。
        idle_ticks = 0
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=30)
                idle_ticks = 0
            except asyncio.TimeoutError:
                idle_ticks += 1
                if idle_ticks >= 10:
                    # T30 P0-3：超时收尾同样补 cancelled（不残留 working 通话行）
                    from api.v1.chat.call_log import record_task_event
                    for _te in _flush_open_calls(open_delegates, journals, user_id,
                                                 session_id, request_id, user_prompt,
                                                 user_images):
                        record_task_event(_te.get("data") or {}, user_id, session_id,
                                          request_id)
                    yield f"data: {_sse({'type': 'error', 'data': 'Agent 响应超时'})}\n\n"
                    break
                yield ": ping\n\n"
                continue

            if event.get("type") == "token" and isinstance(event.get("data"), str):
                full_text.append(event["data"])

            if event.get("type") in ("done", "error"):
                # C6 输出侧审核（2026-10-29）：流结束审核全文，命中 → 警告事件 + 自动工单
                if event.get("type") == "done" and full_text:
                    if _output_audit(user_id, session_id, "".join(full_text), "bridge"):
                        yield f"data: {_sse({'type': 'compliance_warning', 'data': _AUDIT_WARNING})}\n\n"
                # T30：流异常收尾（done 前还有未收尾委派 → cancelled 任务卡终态
                # + 执行日志 flush 到执行窗口会话）
                async for _pe in _task_event_sse(
                        _flush_open_calls(open_delegates, journals, user_id,
                                          session_id, request_id, user_prompt,
                                          user_images),
                        user_id, session_id, request_id):
                    yield _pe
                yield f"data: {_sse(event)}\n\n"
                break

            # T30 通话记录：委派工具起止 → task_event（通话卡状态推进，
            # 与 tool 事件并行不互斥），同步落库 agent_calls
            tes = _task_events(event, open_delegates)
            # T30 P0-3（2026-11-30）：SSE 按 target 分流——委派执行事件
            # （工具卡/进度/产物）服务端路由到执行窗口会话，主对话只收
            # 任务卡事件（执行内容不再挤占主对话上下文；前端剥保留兜底）
            routed = _exec_event_route(event, open_delegates, journals, user_id,
                                       session_id, user_prompt, user_images)
            if routed is not False:
                # P0-4：tool_end flush 结果（摘要/产物/执行窗口会话）附着到
                # 终态任务事件 → agent_calls 摘要列 + 主对话摘要卡
                if isinstance(routed, dict):
                    for te in tes:
                        d = te.get("data") or {}
                        d["summary"] = routed.get("summary") or ""
                        d["artifacts"] = routed.get("artifacts") or {}
                        d["win_sid"] = routed.get("win_sid") or ""
                async for _te in _task_event_sse(tes, user_id, session_id, request_id):
                    yield _te
                continue
            async for _te in _task_event_sse(tes, user_id, session_id, request_id):
                yield _te
            for ui in _ui_events(event):
                yield f"data: {_sse(ui)}\n\n"
            yield f"data: {_sse(event)}\n\n"
    except asyncio.CancelledError:
        # T30 P0-3：停止生成 = 流直接死——未收尾通话同步补 cancelled 终态
        # （agent_calls 不残留 working 行 + 执行日志 flush 到执行窗口）
        from api.v1.chat.call_log import record_task_event
        for _te in _flush_open_calls(open_delegates, journals, user_id,
                                     session_id, request_id, user_prompt,
                                     user_images):
            record_task_event(_te.get("data") or {}, user_id, session_id,
                              request_id)
        # B1-12 停止联动：SSE 被 abort（停止生成）→ 通知 Agent 杀脚本子进程
        try:
            from api.v1.agent.router import send_stop_to_agent
            asyncio.create_task(send_stop_to_agent(user_id, request_id))
        except Exception:
            logger.warning("停止通知发送失败（不影响主流程）", exc_info=True)
    finally:
        cleanup_pending(request_id)


def _ui_events(event: dict) -> list:
    """UI 联动工具拦截：set_theme → theme_event；set_chat_backend → backend_event；
    set_reasoning_effort → effort_event（T10 挂账 2026-11-22 收尾）。
    （工具自身继续正常执行返回，真实切换由前端事件执行）"""
    if event.get("type") == "tool_start":
        data = event.get("data") or {}
        args = data.get("args") or {}
        if data.get("name") == "set_theme" and isinstance(args, dict) \
                and args.get("theme") in ("dark", "light"):
            return [{"type": "theme_event", "data": {"theme": args["theme"]}}]
        if data.get("name") == "set_chat_backend" and isinstance(args, dict) \
                and args.get("backend") in ("auto", "cloud", "local"):
            return [{"type": "backend_event", "data": {"backend": args["backend"]}}]
        if data.get("name") == "set_reasoning_effort" and isinstance(args, dict) \
                and args.get("effort") in ("low", "medium", "high"):
            return [{"type": "effort_event", "data": {"effort": args["effort"]}}]
        if data.get("name") == "set_auto_read" and isinstance(args, dict) \
                and isinstance(args.get("enabled"), bool):
            return [{"type": "auto_read_event", "data": {"enabled": args["enabled"]}}]
    return []


# T30 P2-10 云端第一跳意图决策（2026-12-01）：共享层规则（yuanai_core/pure/
# intent_router.py，云边同源）先分类——规则覆盖 ≥90% 免模型调用（C2 门禁 dev
# 99.0%/99.5% 双窗口过线）；长低置信才豆包 lite 兜底。兜底必须 ainvoke +
# 超时——同步 invoke 会阻塞事件循环（route_chat_mode 的既有问题，本批不扩大）。
async def _judge_intent_llm(prompt: str) -> Optional[str]:
    """豆包 lite 兜底判定（输出组名）。失败/超时/不可解析返回 None。"""
    from config.settings import (
        INTENT_ROUTER_MODEL, INTENT_ROUTER_LLM_TIMEOUT, INTENT_ROUTER_MAX_CHARS)
    from yuanai_core.pure.intent_router import LLM_CLASSIFIER_PROMPT, parse_llm_group
    try:
        llm = get_llm(INTENT_ROUTER_MODEL, reasoning=False, temperature=0,
                      max_tokens=8, usage_purpose="intent_router")
        text = (prompt or "")[:INTENT_ROUTER_MAX_CHARS]
        resp = await asyncio.wait_for(
            llm.ainvoke([("system", LLM_CLASSIFIER_PROMPT.format(message=text))]),
            timeout=INTENT_ROUTER_LLM_TIMEOUT)
        fb = resp.content.strip().lower() if hasattr(resp, "content") else ""
        return parse_llm_group(fb)
    except Exception as e:
        logger.warning("意图兜底判定失败（超时/异常）: %s", e)
        return None


async def _build_intent_decision(prompt: str) -> Optional[dict]:
    """规则先行 → 按需 LLM 兜底 → make_decision。任何异常返回 None（不下发，
    本地 legacy 完整兜底——失败兜底必须让失败可感知）。

    生成矩阵（契约见 yuanai_core/pure/intent_router.py）：
    - direct 命中 → None（direct 永远本地最优先，不下发）
    - 规则置信 ≥0.4 或短消息（策略跳过兜底）→ rule + not_needed
    - 长低置信且兜底开关关 → rule + disabled（消费端不偷偷兜底）
    - 长低置信兜底成功 → llm + ok；超时/异常/不可解析 → rule + failed
      （消费端 fallback=failed 且长低置信时本地补一次兜底）
    """
    from config.settings import INTENT_ROUTER_LLM
    from yuanai_core.pure.intent_router import (
        IntentMatch, classifier, make_decision, match_direct, needs_fallback_llm)
    _t0 = time.time()
    decision = None
    try:
        if match_direct(prompt):
            return None
        intent = classifier.classify(prompt)
        if not needs_fallback_llm(intent, prompt):
            decision = make_decision(intent, "rule", "not_needed")
        elif not INTENT_ROUTER_LLM:
            decision = make_decision(intent, "rule", "disabled")
        else:
            group = await _judge_intent_llm(prompt)
            if group:
                decision = make_decision(IntentMatch(group, 0.7), "llm", "ok")
            else:
                decision = make_decision(intent, "rule", "failed")
        return decision
    except Exception as e:
        logger.warning("意图决策生成异常: %s", e)
        return None
    finally:
        # 日志只记 intent/source/fallback/耗时，不记用户消息全文（隐私纪律）；
        # request_id 在桥接块 await 处补充记录
        if decision:
            logger.info("意图决策: intent=%s source=%s fallback=%s conf=%.2f 耗时=%.0fms",
                        decision["intent"], decision["source"], decision["fallback"],
                        decision.get("confidence", 0), (time.time() - _t0) * 1000)


# T30 通话记录（2026-11-30，方案 agent-relations-2026-11 §5.2，T3/T4 事件双流升级）：
# 委派工具（delegate_to_xxx_agent）起止 → task_event——主对话通话卡状态推进的
# 专门事件流，与 tool 事件并行；状态口径改通话生命周期 working/done/failed/
# cancelled（原 running/done/stopped），事件带 task_id 供落库与通话卡关联；
# 每条 task_event 同步落库 agent_calls（进度/时长/摘要的数据源）。
_DELEGATE_TOOLS = {
    "delegate_to_claude_agent": "claude",
    "delegate_to_automation_agent": "automation",
}


async def _task_event_sse(task_events: list, user_id: int, session_id: str,
                          request_id: str):
    """task_event 落库 + SSE 化（T30 P0-1）：working 建行；终态回写并把
    通话时长补进事件 data.duration_seconds（通话卡「通话 X 秒」）。"""
    from api.v1.chat.call_log import record_task_event
    for te in task_events:
        dur = record_task_event(te.get("data") or {}, user_id, session_id, request_id)
        if dur is not None:
            te["data"]["duration_seconds"] = dur
        yield f"data: {_sse(te)}\n\n"


def _task_events(event: dict, open_delegates: dict) -> list:
    """委派工具起止 → task_event 列表（调用方在每事件处调用；open_delegates
    追踪在飞通话 agent→task_id，流异常终止时 stream_end 事件补 cancelled 终态）。
    T30：tool_end 失败（is_error）→ failed；同 agent 并行委派 v1 不区分
    （一次流内同 agent 同时只一趟通话，与 T3 口径一致）。"""
    import uuid as _uuid
    out = []
    etype = event.get("type")
    data = event.get("data") or {}
    if not isinstance(data, dict):
        data = {}  # token 等事件的 data 是字符串
    name = str(data.get("name") or "")
    if etype == "tool_start" and name in _DELEGATE_TOOLS:
        agent = _DELEGATE_TOOLS[name]
        if agent in open_delegates:
            # LangGraph v2 同一次调用可能双发 start（2026-11-30 T30 防重）——
            # 复用同一通话，不新开 task_id（否则第一行 agent_calls 永远 working）
            return []
        task_id = "c" + _uuid.uuid4().hex[:16]
        open_delegates[agent] = task_id
        out.append({"type": "task_event",
                    "data": {"status": "working", "agent": agent, "tool": name,
                             "task_id": task_id, "args": data.get("args") or {}}})
    elif etype == "tool_end" and name in _DELEGATE_TOOLS:
        agent = _DELEGATE_TOOLS[name]
        task_id = open_delegates.pop(agent, "")
        status = "failed" if data.get("is_error") else "done"
        out.append({"type": "task_event",
                    "data": {"status": status, "agent": agent, "tool": name,
                             "task_id": task_id}})
    elif etype == "progress":
        # T30 P0-2：委派子 Agent 进度心跳（带 sender）→ 通话卡进度/阶段。
        # 无 sender 的 progress（统筹自身脚本进度）不归属通话，维持原样直传。
        sender = str(data.get("sender") or "")
        if sender in open_delegates:
            try:
                cur = int(data.get("current") or 0)
                total = int(data.get("total") or 0)
            except (TypeError, ValueError):
                cur, total = 0, 0
            pct = int(cur * 100 / total) if total > 0 else 0
            out.append({"type": "task_event",
                        "data": {"status": "working", "agent": sender,
                                 "task_id": open_delegates[sender],
                                 "phase": str(data.get("message") or "")[:60],
                                 "progress": {"current": cur, "total": total,
                                              "percent": pct}}})
    elif etype == "stream_end":
        for agent, task_id in list(open_delegates.items()):
            open_delegates.pop(agent, None)
            out.append({"type": "task_event",
                        "data": {"status": "cancelled", "agent": agent,
                                 "task_id": task_id}})
    return out


def _exec_event_route(event: dict, open_delegates: dict, journals: dict,
                      user_id: int, session_id: str, user_prompt: str,
                      user_images: list) -> bool:
    """T30 P0-3（2026-11-30）：委派执行事件分流判定 + 通话日志捕获。
    返回 True = 该事件已路由（抑制原始事件，不进主对话 SSE）。
    口径：
    - tool_start/tool_end（委派工具）→ 捕获/收尾 journal 并 flush 执行窗口；
    - 带 sender 的 progress（在飞通话）→ 进度由任务卡承载（task_event 已发）；
    - image/dashboard/html 产物 → 恰有一个在飞通话时归属该通话（LangGraph
      顺序执行，产物事件必然落在工具 end 前）；不唯一时不抢归属、照常直传。
    委派工具 start 没带 journal 的 end（LangGraph 双发）也抑制——主对话
    不渲染委派卡（通话状态以任务卡为准）。"""
    etype = event.get("type")
    data = event.get("data")
    if etype == "image" and isinstance(data, str):
        # image 事件 data 是 data URL 字符串（schemas.image_event）
        if len(journals) == 1:
            next(iter(journals.values()))["images"].append(data)
            return True
        return False
    if not isinstance(data, dict):
        return False
    name = str(data.get("name") or "")
    if etype == "tool_start" and name in _DELEGATE_TOOLS:
        agent = _DELEGATE_TOOLS[name]
        if agent in journals:
            return True  # LangGraph v2 同调用双发 start（防重）→ 复用首个 journal
        journals[agent] = {
            "task_id": open_delegates.get(agent, ""),
            "agent": agent, "tool": name, "args": data.get("args") or "",
            "images": [], "dash_url": "", "htmls": [],
        }
        return True
    if etype == "tool_end" and name in _DELEGATE_TOOLS:
        agent = _DELEGATE_TOOLS[name]
        j = journals.pop(agent, None)
        if j:
            j["result"] = str(data.get("output") or "")
            j["is_error"] = bool(data.get("is_error"))
            if user_id and session_id:
                # P0-4：flush 返回 {win_sid, summary, artifacts}——调用方附着
                # 到终态任务事件（agent_calls 摘要列 + 主对话摘要卡）
                from api.v1.chat.exec_journal import flush_call
                return flush_call(_get_db(), user_id, j, user_prompt, user_images)
        return True
    if etype == "progress":
        # 委派子 Agent 进度心跳（任务卡已承载）；统筹自身进度照常直传
        return str(data.get("sender") or "") in journals
    if etype in ("dashboard", "html"):
        if len(journals) == 1:
            j = next(iter(journals.values()))
            if etype == "dashboard":
                j["dash_url"] = str(data.get("dashboard_html") or "") \
                    or f"/chat/agent/dashboard/{str(data.get('session_id') or session_id)}"
            else:
                j["htmls"].append(str(data.get("url") or ""))
            return True
        return False
    return False


def _flush_open_calls(open_delegates: dict, journals: dict, user_id: int,
                      session_id: str, request_id: str, user_prompt: str,
                      user_images: list) -> list:
    """T30 P0-3：未收尾通话兜底收尾（done/error 前或客户端停止生成时调用）
    ——cancelled 任务卡终态 + 执行日志 flush（中断占位结果）。
    返回 cancelled task_event 列表（调用方负责落库/发 SSE）。"""
    tes = _task_events({"type": "stream_end"}, open_delegates)
    for j in list(journals.values()):
        j["cancelled"] = True
        info = {}
        if user_id and session_id:
            from api.v1.chat.exec_journal import flush_call
            info = flush_call(_get_db(), user_id, j, user_prompt, user_images) or {}
        # P0-4：中断通话同样带摘要/窗口引用 → 摘要卡标记「已停止」
        for te in tes:
            if (te.get("data") or {}).get("agent") == j.get("agent"):
                te["data"]["summary"] = info.get("summary") or ""
                te["data"]["artifacts"] = info.get("artifacts") or {}
                te["data"]["win_sid"] = info.get("win_sid") or ""
    journals.clear()
    return tes


# C6 输出侧审核（2026-10-29）：流结束时对全文做关键词审核——命中即审计留痕 +
# 自动工单（人工复核队列）+ 前端 compliance_warning 警告卡。
# v1 与输入侧同词库（高置信度关键词，宁可漏检不误伤）；语义审核接模型审核 API 挂账。
_AUDIT_WARNING = "本条回复可能包含违规内容，已按平台规则移交人工复核处理。"


_SUGGEST_PROMPT = (
    "根据以上对话，推测用户接下来最可能问的 3 个问题。"
    "只输出 3 行，每行 ≤40 字、不加序号不加解释，直接写问题本身。"
    "问题要具体可执行，风格与用户当前对话一致。")


async def _followup_suggestions(history_text: str) -> list:
    """追问预测（2026-10-31 用户拍板）：对话完成时用 lite 模型预测用户接下来
    可能问的 3 个问题 → SSE suggestions 事件 → 前端气泡下可点追问。
    仅普通/娱乐对话（无工具调用的轮次）调用；任何异常静默返回空。"""
    from config.settings import (FOLLOWUP_SUGGEST_ENABLED,
                                 FOLLOWUP_SUGGEST_MODEL)
    if not FOLLOWUP_SUGGEST_ENABLED:
        return []
    text = (history_text or "").strip()
    if len(text) < 20:
        return []
    try:
        import asyncio
        from langchain_core.messages import HumanMessage, SystemMessage

        def _invoke():
            from yuanai_core.core.lc import get_llm
            llm = get_llm(FOLLOWUP_SUGGEST_MODEL, temperature=0.7,
                          streaming=False, max_tokens=120,
                          usage_purpose="followup_suggest")
            resp = llm.invoke([
                SystemMessage("你是对话助手的追问预测器。"),
                HumanMessage(f"对话内容：\n{text[-1500:]}\n\n{_SUGGEST_PROMPT}"),
            ])
            return str(resp.content or "")

        out = await asyncio.wait_for(asyncio.to_thread(_invoke), timeout=12)
        items = []
        for line in out.splitlines():
            s = line.strip().lstrip("0123456789.、-*· ").strip()
            if s and len(s) <= 40:
                items.append(s)
            if len(items) >= 3:
                break
        return items
    except Exception:
        return []


def _preflight(req: ChatRequest, request: Request, kind: str,
               check_history: bool = True, claude_whitelist: bool = False) -> None:
    """T23-P2（2026-11-22）：/stream 与 /claude-stream 重复预检收口——
    内容安全闸（C6）+ 欠费限制 + Claude 桥接白名单（C8）。命中直接 raise 4xx。

    check_history：/stream 历史最新用户消息也查（prompt 可能为空的历史续写）；
    claude_whitelist：claude-stream 全部请求白名单；/stream 仅 target=claude
    分支查（留在调用方，普通对话不拦）。
    """
    from config.settings import CLAUDE_BRIDGE_ALLOWED_USERNAMES
    user_id = _get_user_id(request)
    from yuanai_core.pure.content_safety import check_content, audit_log, BLOCK_MESSAGE
    blocked, hit = check_content(req.prompt or "")
    if not blocked and check_history:
        for m in reversed(req.history or []):
            if m.get("role") == "user":
                blocked, hit = check_content(str(m.get("content", "")))
                break
    if blocked:
        audit_log(user_id or 0, kind, hit, req.prompt or "")
        # T54（2026-12-09）：输入硬闸命中 = 极高等级——自动工单 + 分级自动冻结
        #（极高=7 天，AI 自主上限）；管理员在「举报工单」页可误报关单解除
        try:
            _moderate_and_act(_get_db(), user_id or 0, req.session_id or "", None,
                              req.prompt or "", forced_level=4, forced_hits=[hit])
        except Exception:
            logger.warning("输入侧命中自动工单失败（不影响拦截）", exc_info=True)
        raise HTTPException(status_code=400, detail=BLOCK_MESSAGE)
    # 欠费限制（2026-10-30；admin 豁免）。
    # 冻结检查不在此重复——middleware 全局已拦（Redis 60s 缓存，T23-P2）
    if user_id and getattr(request.state, "role", "") != "admin":
        _arrears_msg = _check_arrears(user_id)
        if _arrears_msg:
            raise HTTPException(status_code=403, detail=_arrears_msg)
    # Claude 桥接白名单（C8）
    if claude_whitelist:
        role = getattr(request.state, "role", "")
        username = getattr(request.state, "username", "")
        if role != "admin" and username not in CLAUDE_BRIDGE_ALLOWED_USERNAMES:
            raise HTTPException(status_code=403, detail="无权访问 Claude Code 桥接")


def _moderate_and_act(db, user_id: int, session_id: str, message_id,
                      text: str, forced_level: int = None,
                      forced_hits: list = None) -> None:
    """T54（2026-12-09）AI 自动审核主链：分级扫描 → 自动工单 → 分级自动冻结
    （D2：低仅通知/中1天/高3天/极高7天）→ 谷时异步复核预留（D1）。
    任何异常静默——审核是旁路，不得影响对话保存/生成主链路。"""
    try:
        from yuanai_core.pure.moderation import classify, FREEZE_DAYS, \
            schedule_review_async
        if forced_level:
            level, hit_words = forced_level, list(forced_hits or [])
        else:
            res = classify(text or "")
            level = res.level
            hit_words = [h.word for h in res.hits]
        if level <= 0:
            return
        freeze_days = FREEZE_DAYS.get(level, 0)
        # 先建单（message_id 幂等：重复保存返回 None 即整链跳过，防重复冻结）
        report_id = db.add_moderation_report(user_id, session_id, message_id,
                                             text, level, hit_words, freeze_days)
        if not report_id:
            return
        if freeze_days:
            db.apply_auto_freeze(user_id, level)
        # flash 复核预留（默认关=零消耗；谷时开启后误报自动关单+解冻）
        schedule_review_async(report_id, user_id, session_id, text, level)
    except Exception:
        logger.warning("自动审核失败（不影响主链路）", exc_info=True)


def _check_arrears(user_id: int) -> str:
    """欠费限制（2026-10-30 用户拍板）：显示金额（收款 − 系数成本）≤ -ARREARS_LIMIT
    即欠费满门槛时限制使用。返回提示文案；None = 放行。异常静默放行。
    系数成本按消费时快照系数计算（改系数不影响历史欠费额）。"""
    from config.settings import ARREARS_LIMIT
    if not user_id or ARREARS_LIMIT <= 0:
        return None
    try:
        # T23-P2（2026-11-22）：余额口径收口 db.get_user_balance 单点
        owed = round(-_get_db().get_user_balance(user_id), 6)
        if owed >= ARREARS_LIMIT:
            return (f"账户欠费 ¥{owed:.2f}（显示金额 -¥{owed:.2f}），"
                    f"已限制使用。请联系管理员缴费后恢复。")
    except Exception:
        return None
    return None


def _output_audit(user_id: int, session_id: str, text: str, kind: str = "chat") -> str:
    """输出侧审核：命中返回 hit 词（并已审计+落自动工单），未命中返回空串。"""
    from yuanai_core.pure.content_safety import check_content, audit_log
    blocked, hit = check_content(text or "")
    if not blocked:
        return ""
    audit_log(user_id or 0, f"output_{kind}", hit, (text or "")[:80])
    try:
        _get_db().add_report(user_id or 0, session_id, None,
                             reason=f"输出侧审核命中：{hit}",
                             content_preview=(text or "")[:300],
                             source="auto", kind="message")
    except Exception as e:
        logger.warning("输出审核自动工单落库失败: %s", e)
    return hit


# 信封四字段（视图滤波在 views.py；此处保证扁平化时不丢身份）
_ENVELOPE_KEEP = ("sender", "recipient", "turn", "type")
_ENVELOPE_DEFAULTS = {"sender": "", "recipient": "", "turn": 0, "type": "chat"}


def _env_of(m: dict) -> dict:
    """消息的信封字段子集（等于默认值不保留，payload 更小）"""
    return {k: m[k] for k in _ENVELOPE_KEEP
            if k in m and m[k] != _ENVELOPE_DEFAULTS[k]}


def _usage_event(llm, fallback_model: str = "") -> dict:
    """本次请求 token 消耗 → usage_event（2026-11-06：消息脚注「本次消耗」展示）。
    计费价成本 = 模型定价 × 盈利系数（与「我的用量」卡同口径）；
    桥接路径无云端 LLM 实例 → 空 dict 不发事件。"""
    from yuanai_core.usage import usage_from_llm, model_cost
    u = usage_from_llm(llm)
    if not u:
        return {}
    model = u.get("model") or fallback_model
    try:
        from config.settings import COST_PROFIT_MULTIPLIER
        mult = float(COST_PROFIT_MULTIPLIER)
    except Exception:
        mult = 1.8
    cost = round(model_cost(model, u["input_tokens"], u["output_tokens"]) * mult, 4)
    return {"type": "usage_event",
            "data": {"prompt_tokens": u["input_tokens"],
                     "completion_tokens": u["output_tokens"],
                     "cache_hit_tokens": u["cache_hit_tokens"],
                     "cost": cost, "model": model}}


def _fix_history_for_api(history: list) -> list:
    """清洗历史：工具调用结构（tool_calls/tool）统一扁平化为普通文本。

    云端 API 对 tool 消息有严格配对校验（400: 'Messages with role tool must be a
    response to a preceding message with tool_calls'），而历史里的工具上下文用文本
    表达已足够让模型理解，故全部转为文本，彻底规避结构校验问题。
    信封字段（sender/recipient/turn/type）在扁平化时透传。
    """
    fixed = []
    for m in history:
        role = m.get("role", "")
        if role == "tool":
            fixed.append({"role": "user", "content": f"[工具结果] {str(m.get('content', ''))[:2000]}",
                          **_env_of(m)})
        elif role == "assistant" and m.get("tool_calls"):
            fixed.append({"role": "assistant", "content": m.get("content", ""),
                          **_env_of(m)})
        else:
            fixed.append(m)
    return fixed


def _drop_trailing_prompt_dup(history: list, prompt: str) -> list:
    """末条用户消息与 prompt 同文时从历史剥掉（2026-11-18 分享会话实测）。

    前端把完整消息数组当 history 发（末条即本轮 prompt），后端又单独把
    prompt 追加为末条 user——模型会把最新问题看两遍（实测模型自报
    「本条出现 2 次，重复」）。剥掉历史里的重复末条，prompt 信封的
    turn 计数也随之归位（此前因重复多算 1）。
    """
    if not history or not prompt:
        return history
    last = history[-1]
    if not isinstance(last, dict) or last.get("role") != "user":
        return history
    content = last.get("content") or ""
    if isinstance(content, list):  # 多模态 content（text + image_url）
        content = "".join(
            p.get("text", "") for p in content if isinstance(p, dict))
    return history[:-1] if content == prompt else history


def _langchain_from_items(items: list, prompt: str, images, system_content: str) -> list:
    """items（信封视图输出：role/content/tool_calls）→ langchain input_messages"""
    history = []
    for v in items:
        role = v.get("role", "")
        if role == "user":
            history.append(HumanMessage(content=v.get("content", "")))
        elif role == "assistant":
            history.append(AIMessage(content=v.get("content", "")))
        elif role == "tool":
            history.append(ToolMessage(content=v.get("content", ""),
                                       tool_call_id=v.get("tool_call_id", "")))
    return build_input_messages(prompt=prompt, images_base64=images,
                                history=history,
                                system_message=SystemMessage(content=system_content))


@router.post("/stream")
async def chat_stream(req: ChatRequest, request: Request):
    """SSE 流式聊天（优先走本地 Agent，离线时回退到云端直接调用）"""
    try:
        # V1-2 审批决议请求：云端直连审批卡的 approve/deny 回传（流还挂在原请求上，
        # 此处只配对决议，立即返回空流——不查内容安全、不烧配额、不走 LLM）
        if req.decision and isinstance(req.decision, dict):
            from api.v1.chat.approvals import resolve_decision
            did = req.decision.get("decision_id", "")
            ok = resolve_decision(did, bool(req.decision.get("approve")))
            logger.info("chat/stream 审批决议: %s approve=%s → %s",
                        did[:8], bool(req.decision.get("approve")), "配对成功" if ok else "无挂起审批（超时/迟到）")

            async def _decision_stream():
                yield f"data: {_sse({'type': 'done', 'data': {'decision_resolved': ok}})}\n\n"

            return StreamingResponse(_decision_stream(), media_type="text/event-stream")

        # C6 内容安全闸 + 欠费限制（T23-P2 收口 _preflight——与 /claude-stream
        # 重复五段的公共预检；配额与白名单保留在调用方）
        _preflight(req, request, "chat_stream")
        user_id = _get_user_id(request)
        # 每日消息配额（成本护栏）：admin 不限，user 超限拒绝；Redis 不可用时宽松放行
        from config.settings import DAILY_MESSAGE_QUOTA
        if DAILY_MESSAGE_QUOTA > 0 and getattr(request.state, "role", "") != "admin":
            from api.v1.db_helpers import check_daily_quota
            if not check_daily_quota(f"msg:{user_id}", DAILY_MESSAGE_QUOTA):
                raise HTTPException(status_code=429, detail=f"今日消息额度已用完（{DAILY_MESSAGE_QUOTA} 条/天），请明天再来")

        model = req.model
        # 图片识别（2026-10-16 收窄）：DeepSeek V4.1 Flash 原生支持图像输入，
        # 豆包全系多模态——只有不支持图片的 deepseek-v4-pro 才切豆包（切换有延迟）
        if req.images and model == "deepseek-v4-pro":
            from config.settings import VISION_MODEL
            model = VISION_MODEL

        target = getattr(req, "target_agent", "") or ""
        # T42（2026-12-05）：自动化智能体下线（A 保能力位）——@automation 明确
        # 拒绝（前端入口已同步移除，此处兜底历史窗口/旧客户端；失败可感知）。
        # 浏览器自动化能力以 MCP run_automation 形态保留于本地 CC 终端。
        if target == "automation":
            raise HTTPException(
                status_code=410,
                detail="自动化智能体已下线（2026-12）：浏览器自动化能力已并入本机 Claude Code 终端，请切换到 CC 窗口使用")
        # C8（2026-10-29）：target=claude 与 /claude-stream 同白名单——
        # 此前经 /stream 可绕过桥接白名单（审计 13 条）
        if target == "claude":
            from config.settings import CLAUDE_BRIDGE_ALLOWED_USERNAMES
            role = getattr(request.state, "role", "")
            username = getattr(request.state, "username", "")
            if role != "admin" and username not in CLAUDE_BRIDGE_ALLOWED_USERNAMES:
                raise HTTPException(status_code=403, detail="无权访问 Claude Code 桥接")
        # 娱乐模式（E1）：纯云端智能体——强制跳过本地 Agent 桥接、忽略 @定向
        # （娱乐模式不委派），专属娱乐人设提示接管
        ent_mode = getattr(req, "chat_mode", "work") == "entertainment"
        # 模式自主路由（2026-10-22）：每轮消息判定娱乐/工作（单向切换：关键词零成本
        # + 无信号时豆包 lite 兜底）——模型自主识别意图并切换，前端分段开关跟随
        # mode_event。@定向尊重用户显式指定，不路由。
        mode_event = None
        if not target:
            from yuanai_core.pure.chat_mode_router import route_chat_mode
            from config.settings import CHAT_MODE_ROUTER_TIMEOUT
            _cur_mode = "entertainment" if ent_mode else "work"
            # T33-C4：判定去阻塞——同步 llm.invoke 最长数秒拖住首字，改 to_thread
            # + 1.5s 超时（超时/异常保持现状；判定是增强不是阻塞）
            try:
                decided = await asyncio.wait_for(
                    asyncio.to_thread(route_chat_mode, req.prompt or "", _cur_mode),
                    timeout=CHAT_MODE_ROUTER_TIMEOUT)
            except Exception:
                decided = _cur_mode
            if decided != _cur_mode:
                ent_mode = decided == "entertainment"
                mode_event = {"type": "mode_event", "data": {"mode": decided}}
        # N3 云端/本地三态（2026-11-06）：auto=现状（优先桥接，离线回退云端）/
        # cloud=强制云端不桥接 / local=强制本机（离线报错不回退）。
        # 用户命令（「切到云端」「用我的电脑」）与模型工具 set_chat_backend 双入口；
        # 娱乐模式天然纯云端（强制 cloud）；与 chat_mode 正交。
        backend = getattr(req, "chat_backend", "auto") or "auto"
        if backend not in ("auto", "cloud", "local"):
            backend = "auto"
        if ent_mode:
            backend = "cloud"
        backend_event = None
        if not target:
            from yuanai_core.pure.chat_mode_router import route_chat_backend
            decided_backend = route_chat_backend(req.prompt or "", backend)
            if decided_backend != backend:
                backend = decided_backend
                backend_event = {"type": "backend_event", "data": {"backend": backend}}

        # ---- T30 P2-10 云端第一跳意图决策（2026-12-01）----
        # 条件全满足才生成：开关开 / 有用户 / 非强制云端 / backend 已定稿非 cloud /
        # 未 @定向子智能体 / prompt 非空 / 对端在线且声明 cloud_intent_v1 feature
        # （旧 exe/claude_bridge 不传 features 天然排除，零感知零成本）。
        # 规则路径零 API 成本——提前 create_task 与历史/记忆构建并行，桥接块前
        # await（规则路径此时早已算完，零延迟）。
        intent_task = None
        from config.settings import INTENT_ROUTER_ENABLED
        if (INTENT_ROUTER_ENABLED and user_id and not req.force_cloud
                and backend != "cloud" and target in ("", "orchestrator")
                and (req.prompt or "").strip()):
            from api.v1.agent.router import get_agent_with_features
            from yuanai_core.pure.intent_router import AGENT_FEATURE_CLOUD_INTENT
            _ws, _features = get_agent_with_features(user_id)
            if _ws is not None and AGENT_FEATURE_CLOUD_INTENT in _features:
                intent_task = asyncio.create_task(_build_intent_decision(req.prompt or ""))
                # 异常路径兜底：决策内部已 try/except，此回调防
                # 「Task was destroyed but it is pending」告警
                intent_task.add_done_callback(
                    lambda t: t.cancelled() or t.exception())

        history = []
        # 信封数组：与 history 锁步构建（system 首项 + 截断说明 + 历史各项 + 末位 prompt 项），
        # 再随 payload 传给本地 Agent（build_input_messages 会重建 dict 丢附加键，
        # 信封必须走并行数组——message.py 协议）
        envelopes = [{}]  # index 0 = system
        # 上下文护栏：历史只保留最近 60 条——更早的对话已由记忆机制折叠进
        # 长期记忆（system prompt 已注入），避免主对话无限增长打爆上下文。
        # 小窗会话（持久定向子智能体，如 @自动化）放宽到 200 条：长任务对话
        # 不被主对话口径切断（@Claude 走 claude-stream 天然不截断）
        hist_limit = 200 if (target and not ent_mode) else 60
        raw_history = req.history[-hist_limit:] if len(req.history) > hist_limit else req.history
        # 防重复发送：历史末条即本轮 prompt（前端整组 history 所致）→ 剥掉，
        # 否则模型把最新问题看两遍（信封计数一并归位）
        raw_history = _drop_trailing_prompt_dup(raw_history, req.prompt or "")
        truncated = len(req.history) > hist_limit
        if truncated:
            # P4 归档提示：被整理的历史按说话人计数（群聊里各智能体的段落去向可见）
            from collections import Counter
            dropped = req.history[:-hist_limit]
            cnt = Counter(str(m.get("sender") or m.get("role")) for m in dropped)
            parts = []
            for s, n in cnt.most_common(3):
                label = {"claude": "Claude Code", "automation": "自动化",
                         "orchestrator": "小元AI", "user": "你"}.get(s, s)
                parts.append(f"{label} {n} 条")
            note = (f"（更早的对话已整理进长期记忆"
                    f"{'；被整理：' + '、'.join(parts) if parts else ''}，见上方用户信息）")
            history.append(HumanMessage(content=note))
            envelopes.append({})
        turn = 0
        for m in _fix_history_for_api(raw_history):
            msg_role = m.get("role", "")
            content = m.get("content", "")
            if msg_role == "user":
                history.append(HumanMessage(content=content))
                turn += 1
            elif msg_role == "assistant":
                history.append(AIMessage(content=content))
            elif msg_role == "tool":
                # 工具执行结果消息 — 保留在上下文中让模型知晓历史工具调用
                history.append(ToolMessage(content=content, tool_call_id=m.get("tool_call_id", "")))
            envelopes.append(_env_of(m))
        # 末位 prompt 项信封（新用户消息：sender=user，定向 target，轮次=历史 user 数+1）
        envelopes.append({"sender": "user", "recipient": target,
                          "turn": turn + 1, "type": "chat"})

        # C8（2026-10-29）：服务端固定 canonical system prompt——客户端提交的
        # system_prompt 一律忽略（审计 13 条：客户端可覆盖平台人设/安全指令）。
        # 人设单一事实源 = 后台设定中心 chat_system_prompt（热更新，前端同源读取）。
        # 提示词优化（2026-11-14）：能力说明 CAPABILITY_NOTE 服务端同源注入，
        # 与前端拼装一致（此前只在 ChatPage 拼接、服务端实际不生效）
        from config.settings import CHAT_SYSTEM_PROMPT, CAPABILITY_NOTE
        system_prompt = f"{CHAT_SYSTEM_PROMPT}\n\n{CAPABILITY_NOTE}".strip()
        # T37 C3（2026-12-04）：项目说明书注入（静态段在 CAPABILITY_NOTE 之后、
        # 动态记忆之前——保持稳定前缀缓存结构不变）
        if _OVERVIEW:
            system_prompt = f"{system_prompt}\n\n{_OVERVIEW}"
        # 注意（2026-10-17）：桥接路径不在此注入自报——本地统筹用自己的
        # orch_model（AGENT_MODEL_MAP）注入，此处用 req.model 会造成两条互斥
        # 的「你实际运行的模型 ID」；自报注入只在云端回退分支做

        # 获取当前用户 ID
        user_id = _get_user_id(request)

        # 注入用户记忆到 system prompt（2026-10-22 移尾，缓存优化）：静态提示
        # 在前构成稳定前缀（DeepSeek 自动前缀缓存跨会话/跨用户命中），
        # 动态记忆收尾——记忆折叠变化不击穿整条 system 前缀缓存
        if user_id:
            from db.session import get_db
            # V1-3 命中统计：对话注入点 mark_hit=True（零命中 90 天归档判定）
            memory = get_db().get_user_memory(user_id, mark_hit=True)
            if memory:
                system_prompt = f"{system_prompt}\n\n关于当前用户的已知信息（请用它来个性化回复）：\n{memory}"
            # T30 P1-9（2026-12-01）：agent 私有层注入——统筹注入「自己索引
            # + 各 agent 索引」（方案 §5.4：统筹可读各索引做委派决策，不读全文）
            from yuanai_core.agent_memory import inject_context
            agent_mem = inject_context(user_id, "orchestrator")
            if agent_mem:
                system_prompt = f"{system_prompt}\n\n{agent_mem}\n（需要细节时用 get_agent_memory 工具按主题名读取）"

        input_messages = build_input_messages(
            prompt=req.prompt,
            images_base64=req.images,
            history=history,
            system_message=SystemMessage(content=system_prompt),
        )

        # 设置当前用户上下文，知识库检索时自动过滤私有/共享
        current_user_id.set(user_id if user_id else 0)
        from yuanai_core.core.lc import current_llm_user_id
        current_llm_user_id.set(user_id if user_id else 0)
        current_session_id.set(getattr(req, "session_id", "") or "")

        # --- 尝试走本地 Agent WebSocket 桥接（N3：cloud 强制跳过；local 必须桥接） ---
        if user_id and not req.force_cloud and backend != "cloud":
            from api.v1.agent.router import forward_to_agent, get_pending_queue
            import uuid as _uuid

            agent_request_id = str(_uuid.uuid4())
            # T30 P2-10：等第一跳意图决策（规则路径已并行算完，零延迟）。
            # 非 None 才加键——旧 payload 形状保持不变（旧 exe 无感）
            intent_decision = None
            if intent_task is not None:
                # T33-C4：等决策设 0.35s 上限——规则路径早已并行算完零延迟，
                # 只卡 LLM 兜底慢路径；超时=决策缺失，本地 orchestrator legacy
                # 规则兜底（日志 intent=skipped）
                from config.settings import INTENT_AWAIT_TIMEOUT
                try:
                    intent_decision = await asyncio.wait_for(intent_task, timeout=INTENT_AWAIT_TIMEOUT)
                except Exception:
                    intent_decision = None
                    logger.info("意图决策等待超时 (req=%s): intent=skipped 本地规则兜底",
                                agent_request_id[:8])
                if intent_decision:
                    logger.info("意图决策下发 (req=%s): intent=%s source=%s fallback=%s",
                                agent_request_id[:8], intent_decision["intent"],
                                intent_decision["source"], intent_decision["fallback"])
            agent_chat_request = {
                "type": "chat_request",
                "request_id": agent_request_id,
                "session_id": getattr(req, "session_id", ""),
                "user_id": user_id,
                "messages": input_messages,
                "images": req.images,
                # 聊天框推理强度开关（low/high）透传本地 Agent
                "reasoning_effort": req.reasoning_effort if req.reasoning_effort in ("low", "medium", "high") else "low",
                # @指定智能体（群聊式定向委派；空=统筹自行路由）
                "target_agent": target,
                # 消息信封（与 messages 等长，本地 Agent 视图滤波用）
                "envelopes": envelopes,
            }
            if intent_decision:
                agent_chat_request["intent_decision"] = intent_decision
            bridged_request_id = await forward_to_agent(user_id, agent_chat_request)

            if bridged_request_id:
                logger.info("chat/stream → Agent 桥接 (user=%s, req=%s)", user_id, bridged_request_id[:8])
                queue = get_pending_queue(bridged_request_id)
                return StreamingResponse(_bridge_sse(queue, bridged_request_id, user_id,
                                                     [mode_event, backend_event],
                                                     session_id=getattr(req, "session_id", "") or "",
                                                     user_prompt=req.prompt or "",
                                                     user_images=req.images or []),
                                         media_type="text/event-stream")
            if backend == "local":
                # 本地模式（N3）：本机 Agent 离线 → 明确报错，不回退云端
                logger.info("chat/stream 本地模式 Agent 离线 → 拒绝回退 (user=%s)", user_id)

                async def _local_offline_stream():
                    yield f"data: {_sse({'type': 'error', 'data': '本地模式：本机 Agent 当前离线。请先启动电脑上的小元AI Agent，或切换到云端/自动模式。'})}\n\n"

                return StreamingResponse(_local_offline_stream(), media_type="text/event-stream")

        # --- 回退：云端直接调用 LLM ---
        logger.info("chat/stream → 云端直接调用 (user=%s, agent offline)", user_id)
        # 视图滤波：云端直连（或 Agent 离线回退）按 viewer 身份裁剪历史
        # （信封全空时 view_for 退化为直通 = 旧行为）
        from yuanai_core.core.views import view_for
        viewer = target or "orchestrator"
        fixed_items = _fix_history_for_api(raw_history)
        fixed_envs = envelopes[1 + (1 if truncated else 0):-1]
        view = view_for(viewer, fixed_items, envelopes=fixed_envs)
        input_messages = _langchain_from_items(view, req.prompt, req.images, system_prompt)

        # 离线系统提示（2026-10-12 根治「重复工具调用 + 简单任务也打算委派」）：
        # 前端原提示含「你可以委派的Agent：delegate_to_xxx」段——那些工具只存在于
        # 本地 Agent 进程，云端回退里不存在，模型反复发起不存在的工具调用（同一个
        # 工具名连续多次）。云端直连必须整段重写去委派化，不再拼接原提示。
        # 记忆注入：用户记忆已注入 system_prompt，这里重写会丢——重新注入。
        from yuanai_core.core.chat import limited_tools
        # 娱乐模式用专属人设提示，否则云端回退提示（均重写去委派化）
        offline_prompt = _ENTERTAINMENT_SYSTEM_PROMPT if ent_mode else _OFFLINE_SYSTEM_PROMPT
        # E4 搜索联动：注入当前日期——模型知识截止滞后，资讯类搜索会拿旧年份
        # （如 2025）构造 query，热点结果全是陈年旧闻
        # 2026-10-23 修复：服务器时区是 UTC，datetime.now() 曾差 8 小时——
        # 统一走北京时间权威来源
        from yuanai_core.pure.beijing_time import beijing_now
        _now = beijing_now()
        _week = ("一", "二", "三", "四", "五", "六", "日")[_now.weekday()]
        offline_prompt += (f"\n\n今天是 {_now.strftime('%Y年%m月%d日')} 星期{_week}。"
                           f"搜索资讯时用当前年份（{_now.year}）构造 query。")
        if not ent_mode and target and target in ("analysis", "collection", "claude"):
            role_hint = {"analysis": "数据分析", "collection": "数据采集",
                         "claude": "Claude Code"}[target]
            offline_prompt += (f"\n本轮用户 @{role_hint} 指定由「{role_hint}智能体」回答："
                               f"从此刻起你就是{role_hint}智能体本人，直接以该身份与口吻回答，"
                               f"不要自称小元AI或统筹助手，不要提及委派过程或身份切换。")
        # 模型如实自报（2026-10-16 起，2026-10-17 归一化+模板化）：
        # 模板来自后台设定中心 self_report_template（模型 ID 运行时真值填充）
        from yuanai_core.core.lc import resolve_model_id
        from config.settings import self_report_text
        offline_prompt += "\n\n" + self_report_text(resolve_model_id(model))
        # 记忆注入放最尾（2026-10-22 移尾，缓存优化）：DeepSeek 自动前缀缓存——
        # 静态提示在前构成稳定前缀（跨会话/跨用户命中），日期/自报/记忆等
        # 动态内容全部收尾，变化只损失尾段，不击穿整条 system 缓存。
        # 记忆注入：用户记忆已注入 system_prompt，这里重写会丢——重新注入。
        if user_id:
            from db.session import get_db as _db
            try:
                mem = _db().get_user_memory(user_id, mark_hit=True)  # V1-3 注入点命中统计
                if mem:
                    offline_prompt += (f"\n\n关于当前用户的已知信息（请用它来个性化回复）：\n{mem}")
                # T30 P1-9：agent 私有层索引注入（与主路径同口径）
                from yuanai_core.agent_memory import inject_context as _inject_agent_mem
                agent_mem = _inject_agent_mem(user_id, "orchestrator")
                if agent_mem:
                    offline_prompt += (f"\n\n{agent_mem}\n（需要细节时用 get_agent_memory 工具按主题名读取）")
            except Exception:
                pass
        input_messages[0]["content"] = offline_prompt
        # T57（2026-12-09）：本地终端按需推荐口径（已装→引导启动；未装→按需一句
        # 话引导，不推销）——动态段放静态提示后
        _local_note = _local_install_note(user_id)
        if _local_note:
            input_messages[0]["content"] = input_messages[0]["content"] + _local_note
        # T56 C6（2026-12-09）：安装说明书检索式注入（放记忆后、赋值前——命中
        # 时完整呈现官方安装步骤，不凭印象编造；T57 起带 user_id：已装用户
        # 不推安装步骤）
        _guide = _install_guide_injection(req.prompt or "", user_id)
        if _guide:
            input_messages[0]["content"] = input_messages[0]["content"] + _guide
        effort = req.reasoning_effort if req.reasoning_effort in ("low", "medium", "high") else "low"
        llm = get_llm(model, temperature=req.temperature, verbose=False, streaming=True,
                      reasoning_effort=effort)

        # T46（2026-12-07 用户诉求「切换页面时 AI 也应异步生成」）：生成任务与
        # SSE 中继解耦——此前生成直接跑在 StreamingResponse 生成器里，客户端一断
        # （整页刷新/切页/断网）生成器即被取消，本轮回复整体丢失。现在生成放进
        # 独立后台任务：断开只终止中继，生成继续跑完；done 帧没送达客户端时
        # 服务端兜底落库（幂等哈希 id），用户回来刷新即见。
        ev_queue: "asyncio.Queue" = asyncio.Queue()
        done_delivered = asyncio.Event()   # 中继把 done 帧真正发出后置位
        disconnected = asyncio.Event()     # 中继退出（客户端断开/取消）置位

        def _q_put(item):
            # 断开后丢弃事件（内容已进 full_text，落库不依赖中继）；满则兜底丢
            if disconnected.is_set():
                return
            try:
                ev_queue.put_nowait(item)
            except asyncio.QueueFull:
                pass

        async def _gen_task():
            full_text = []   # C6：输出全文缓冲（流结束审核）
            try:
                if mode_event:
                    _q_put(mode_event)
                if backend_event:
                    _q_put(backend_event)
                # 同名工具单轮最多调 3 次（防重复调用死循环）+ LangGraph 轮数上限
                # V1-2 审批分层：云端直连工具链过 gate（L2 审批卡 / L3 拦截 / L0-L1 无感）
                from yuanai_core.pure.tool_gate import gate as _tool_gate
                from api.v1.chat.approvals import await_decision as _await_decision
                async for event in stream_agent_events(
                        llm, input_messages, limited_tools(all_tools),
                        gate_fn=_tool_gate,
                        gate_wait=lambda did: _await_decision(did, user_id=user_id)):
                    if event.get("type") == "approval" and (event.get("data") or {}).get("source") == "cloud":
                        _gate_audit(user_id, "L2 ask", event["data"])
                    if event.get("type") == "tool_end" and (event.get("data") or {}).get("gate"):
                        _gate_audit(user_id, event["data"]["gate"], event["data"])
                    if event.get("type") == "token" and isinstance(event.get("data"), str):
                        full_text.append(event["data"])
                    if event.get("type") == "done":
                        # 本次 token 消耗（2026-11-06）：消息脚注展示——usage_event
                        # 必须抢在 done 之前发（前端 done 后不再处理后续事件）
                        _u = _usage_event(llm, model)
                        if _u:
                            _q_put(_u)
                        # T33-C4：追问预测不再 done 前串行调用（最长 12s 假 loading），
                        # 改由前端 done 后异步拉 GET /chat/followups/{session_id}
                    for ui in _ui_events(event):
                        _q_put(ui)
                    _q_put(event)
                # C6 输出侧审核（2026-10-29）：流结束审核全文，命中 → 警告事件 + 自动工单
                if full_text and _output_audit(user_id, getattr(req, "session_id", "") or "", "".join(full_text), "cloud"):
                    _q_put({'type': 'compliance_warning', 'data': _AUDIT_WARNING})
            except Exception as e:
                # exc_info：异常来自哪一行一眼可见（曾出现「string indices must be integers」
                # 无法定位——只打 str(e) 丢了堆栈）
                logger.error("SSE 流式聊天异常: %s", e, exc_info=True)
                _q_put({'type': 'error', 'data': _SAFE_ERROR})
            finally:
                # 断连兜底落库：等 done 帧送达信号（中继活着时毫秒级到达），
                # 超时=客户端已不在 → 服务端保存本轮（用户回来刷新可见）
                try:
                    await asyncio.wait_for(done_delivered.wait(), timeout=5)
                except Exception:
                    pass
                if not done_delivered.is_set():
                    try:
                        await _persist_orphan_turn(req, user_id, "".join(full_text))
                    except Exception:
                        logger.error("断连兜底落库失败 (session=%s)", getattr(req, "session_id", ""), exc_info=True)
                _q_put(None)  # 哨兵：中继收尾退出

        async def _relay():
            # T64（2026-12-11 生产故障）：30s 心跳注释帧（与 _bridge_sse 同款）——
            # 云端直连分支模型/工具静默期同样会被 nginx 300s 空闲超时切断；
            # 累计 20 次（10 分钟）无事件判真挂起，发错误帧收尾（不让 loading 永久卡住）
            idle_ticks = 0
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(ev_queue.get(), timeout=30)
                        idle_ticks = 0
                    except asyncio.TimeoutError:
                        idle_ticks += 1
                        if idle_ticks >= 20:
                            yield f"data: {_sse({'type': 'error', 'data': '响应超时，请重试'})}\n\n"
                            return
                        yield ": ping\n\n"
                        continue
                    if event is None:
                        return
                    frame = f"data: {_sse(event)}\n\n"
                    if event.get("type") == "done":
                        # done 帧送出后（yield 恢复 = send 已完成）置送达标记——
                        # 客户端已收 done 会自行落库，服务端不再兜底防双写
                        yield frame
                        done_delivered.set()
                        continue
                    yield frame
            finally:
                disconnected.set()

        asyncio.create_task(_gen_task())
        return StreamingResponse(_relay(), media_type="text/event-stream")
    except HTTPException:
        # 2026-10-19 修复：此前外层 except Exception 吞掉 HTTPException——配额 429 被改写成 500
        raise
    except Exception as e:
        logger.error("聊天请求初始化失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.post("/claude-stream")
async def claude_stream(req: ChatRequest, request: Request):
    """Claude Code 桥接对话：转发给该用户本机的 Agent（mode=claude 分支），离线时回退云端 LLM

    路由：CLAUDE_BRIDGE_AGENT_ID > 0 时走共享桥接（固定 agent_id，多用户共用一台本机）；
    否则转发给 agent_id == 当前用户 user_id 的 Agent（每用户一台本机，多 PC 天然扩展）。
    访问控制：仅 admin 或 CLAUDE_BRIDGE_ALLOWED_USERNAMES 白名单用户。
    """
    from config.settings import CLAUDE_BRIDGE_AGENT_ID

    # V1-2 审批决议：云端直连审批（本端回退分支）的决议在云端注册表配对——
    # 桥接审批（agent 端 _wait_decision）不在表内，放行继续转发，互不干扰
    if req.decision and isinstance(req.decision, dict):
        from api.v1.chat.approvals import resolve_decision
        did = req.decision.get("decision_id", "")
        ok = resolve_decision(did, bool(req.decision.get("approve")))
        if ok:
            logger.info("claude-stream 云端审批决议: %s approve=%s 配对成功", did[:8])

            async def _decision_stream():
                yield f"data: {_sse({'type': 'done', 'data': {'decision_resolved': True}})}\n\n"

            return StreamingResponse(_decision_stream(), media_type="text/event-stream")

    # C6 内容安全闸 + 桥接白名单（C8）+ 欠费限制（T23-P2 收口 _preflight）
    _preflight(req, request, "claude_stream", check_history=False,
               claude_whitelist=True)

    try:
        user_id = _get_user_id(request)
        model = req.model

        # DeepSeek 不支持图片 → 自动切豆包多模态
        if req.images and "deepseek" in model:
            from config.settings import VISION_MODEL
            model = VISION_MODEL

        history = []
        envelopes = [{}]  # 与 /stream 同构：system 首项 + 历史 + 末位 prompt 项
        fixed_items = _fix_history_for_api(
            _drop_trailing_prompt_dup(req.history, req.prompt or ""))
        turn = 0
        for m in fixed_items:
            if m.get("role") == "user":
                history.append(HumanMessage(content=m.get("content", "")))
                turn += 1
            elif m.get("role") == "assistant":
                history.append(AIMessage(content=m.get("content", "")))
            elif m.get("role") == "tool":
                history.append(ToolMessage(content=m.get("content", ""), tool_call_id=m.get("tool_call_id", "")))
            envelopes.append(_env_of(m))
        envelopes.append({"sender": "user", "recipient": "claude",
                          "turn": turn + 1, "type": "chat"})

        # C8（2026-10-29）：服务端固定 canonical system prompt（与 /stream 同源）
        from config.settings import CHAT_SYSTEM_PROMPT
        input_messages = build_input_messages(
            prompt=req.prompt,
            images_base64=req.images,
            history=history,
            system_message=SystemMessage(content=CHAT_SYSTEM_PROMPT),
        )
        # P1-6：CC 读自家分享链接——末条 user 消息展开注入（桥接转发与
        # 云端回退共用同一份消息，一处展开两端生效）
        _last = input_messages[-1] if input_messages else None
        if _last and _last.get("role") == "user":
            _lc = _last.get("content", "")
            if isinstance(_lc, str):
                _last["content"] = _expand_share_links(_lc)
            elif isinstance(_lc, list):
                for _part in _lc:
                    if isinstance(_part, dict) and _part.get("type") == "text":
                        _part["text"] = _expand_share_links(_part.get("text", ""))
                        break
        current_user_id.set(user_id if user_id else 0)
        from yuanai_core.core.lc import current_llm_user_id
        current_llm_user_id.set(user_id if user_id else 0)
        current_session_id.set(getattr(req, "session_id", "") or "")

        # 目标 agent（2026-11-08 修复「Claude 说自己在云端」）：优先当前用户
        # 自己的绑定设备（N1 多设备口径，get_agent 走 agent_devices.user_id
        # 绑定映射）；无绑定设备/离线时回退共享桥接账号（CLAUDE_BRIDGE_AGENT_ID）。
        # 此前固定走共享桥接（或 user_id 直连旧模式），机器模式（agent_id≠user_id）
        # 下用户设备永不被问询 → 云端回退分支假扮 Claude
        from api.v1.agent.router import forward_to_agent, get_pending_queue
        import uuid as _uuid

        agent_request_id = str(_uuid.uuid4())
        agent_chat_request = {
            "type": "chat_request",
            "request_id": agent_request_id,
            "session_id": req.session_id,
            "user_id": user_id,
            "messages": input_messages,
            "images": req.images,
            "mode": "claude",  # 本机 Agent 的 claude 分支
            "decision": req.decision,  # 审批决议原样转发（无则 None）
            "envelopes": envelopes,
        }
        # T56 C4（2026-12-09）：请求带 project_id → 云端按注册表解析文件夹名
        # 一并下发本机（机器侧 ensure_project 幂等就绪 + 再校验，云边双守）。
        # 查不到/已归档/不归属当前用户 → 不下发，本机回落全局目录，不阻断对话
        if req.project_id:
            try:
                _proj = _get_db().get_project(req.project_id, user_id)
                if _proj and _proj.get("status") == "active":
                    agent_chat_request["project_id"] = _proj["id"]
                    agent_chat_request["project_name"] = _proj["name"]
            except Exception:
                pass
        bridged_request_id = await forward_to_agent(user_id, agent_chat_request)
        target_agent_id = user_id
        if not bridged_request_id and CLAUDE_BRIDGE_AGENT_ID > 0 and CLAUDE_BRIDGE_AGENT_ID != user_id:
            bridged_request_id = await forward_to_agent(CLAUDE_BRIDGE_AGENT_ID, agent_chat_request)
            target_agent_id = CLAUDE_BRIDGE_AGENT_ID
        if bridged_request_id:
            logger.info("chat/claude-stream → Claude 桥接 (target=%s, user=%s, session=%s, req=%s)",
                        target_agent_id, user_id, req.session_id, bridged_request_id[:8])
            queue = get_pending_queue(bridged_request_id)
            return StreamingResponse(_bridge_sse(queue, bridged_request_id, target_agent_id,
                                                 session_id=getattr(req, "session_id", "") or "",
                                                 user_prompt=req.prompt or "",
                                                 user_images=req.images or []),
                                     media_type="text/event-stream")

        # 回退：云端直接调用 LLM
        logger.info("chat/claude-stream → Claude 桥离线，云端回退 (user=%s)", user_id)
        # 视图滤波：以 Claude 身份裁剪历史（信封全空退化为直通）
        from yuanai_core.core.views import view_for
        view = view_for("claude", fixed_items, envelopes=envelopes[1:-1])
        # C8：回退分支同样用服务端固定提示（此后整段重写为去委派化离线提示）
        input_messages = _langchain_from_items(view, req.prompt, req.images, CHAT_SYSTEM_PROMPT)
        # P1-1 回退提示重写（2026-11-09）：云端兜底如实自报身份，不再假扮本机
        # Claude Code；提示词优化（2026-11-14）：与 /stream 回退对齐——注入
        # cloud_fallback 身份卡（能力边界单一事实源）与当前日期。
        # T57（2026-12-09 用户拍板「云端才是核心」）：删强制自报「本地 Claude
        # Code 离线」开场白与结尾引导——云端直接应答，本机能力按需说明。
        offline_prompt = (
            "你是小元AI，本次对话由你在云端直接应答。"
            "你手头没有本机电脑的任何信息（工作目录/文件/进程/代码），"
            "涉及本机状态的问题一律如实说「不清楚，本机 Claude Code 在线后可以帮你查」，"
            "绝不编造本机信息；用户要求改代码/跑终端任务时说明该能力需要本机 Claude Code。"
            "不要提及「委派」、不要调用任何 delegate 工具。可以直接使用云端工具完成任务。"
            "简洁回复，任务完成时用自然语言总结本次完成了什么（几句话要点）。"
        )
        # 身份卡注入（与 /stream 回退同源，能力边界单一事实源）
        try:
            from yuanai_core.agent_docs import agent_doc as _agent_doc
            _CC_DOC = _agent_doc("cloud_fallback")
            if _CC_DOC:
                offline_prompt += "\n\n" + _CC_DOC
        except Exception:
            pass
        # T37 C3（2026-12-04）：项目说明书注入（「能干什么/项目是什么」直接可答）
        if _OVERVIEW:
            offline_prompt += "\n\n" + _OVERVIEW
        # 模型如实自报（2026-10-17 补齐：claude-stream 回退此前漏注入）
        from yuanai_core.core.lc import resolve_model_id
        from config.settings import self_report_text
        offline_prompt += "\n\n" + self_report_text(resolve_model_id(model))
        # T57（2026-12-09）：本地终端按需推荐口径（已装→引导启动；未装→按需引导）
        _local_note = _local_install_note(user_id)
        if _local_note:
            offline_prompt += _local_note
        input_messages[0]["content"] = offline_prompt
        # T56 C6（2026-12-09）：安装说明书检索式注入（CC 离线时问安装/环境
        # 同样完整呈现官方步骤；T57 起带 user_id：已装用户不推安装步骤）
        _guide = _install_guide_injection(req.prompt or "", user_id)
        if _guide:
            input_messages[0]["content"] = input_messages[0]["content"] + _guide
        llm = get_llm(model, temperature=req.temperature, verbose=False, streaming=True)

        async def event_stream():
            try:
                # P1-2（2026-11-09）：兜底独立说话人——首个事件声明 cloud_fallback
                # 身份（前端气泡转挂「云端兜底」，落库 META.s 不再混记 claude）
                yield f"data: {_sse({'type': 'agent', 'data': {'sender': 'cloud_fallback'}})}\n\n"
                from yuanai_core.core.chat import limited_tools
                # V1-2 审批分层：云端直连工具链过 gate（同 /stream 回退）
                from yuanai_core.pure.tool_gate import gate as _tool_gate
                from api.v1.chat.approvals import await_decision as _await_decision
                full_text = []  # C6：输出全文缓冲（流结束审核）
                async for event in stream_agent_events(
                        llm, input_messages, limited_tools(all_tools),
                        gate_fn=_tool_gate,
                        gate_wait=lambda did: _await_decision(did, user_id=user_id)):
                    if event.get("type") == "approval" and (event.get("data") or {}).get("source") == "cloud":
                        _gate_audit(user_id, "L2 ask", event["data"])
                    if event.get("type") == "tool_end" and (event.get("data") or {}).get("gate"):
                        _gate_audit(user_id, event["data"]["gate"], event["data"])
                    if event.get("type") == "token" and isinstance(event.get("data"), str):
                        full_text.append(event["data"])
                    if event.get("type") == "done":
                        # 本次 token 消耗（2026-11-06）：同 /stream——done 之前发
                        _u = _usage_event(llm, model)
                        if _u:
                            yield f"data: {_sse(_u)}\n\n"
                    for ui in _ui_events(event):
                        yield f"data: {_sse(ui)}\n\n"
                    yield f"data: {_sse(event)}\n\n"
                # C6 输出侧审核（2026-10-29）
                if full_text and _output_audit(user_id, getattr(req, "session_id", "") or "", "".join(full_text), "claude_fallback"):
                    yield f"data: {_sse({'type': 'compliance_warning', 'data': _AUDIT_WARNING})}\n\n"
            except Exception as e:
                logger.error("claude-stream 云端回退异常: %s", e)
                yield f"data: {_sse({'type': 'error', 'data': _SAFE_ERROR})}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("claude-stream 请求初始化失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.get("/cc-activity")
async def cc_activity(request: Request):
    """P3-5（2026-11-09）执行观测面进对话：CC 私聊窗显示电脑执行状态。
    复用 /admin/agent-status 的活动合并（WS + 离线上报），返回本用户绑定设备
    /共享桥接的最近活动与年龄——愿景「手机看电脑在干什么」的对话内闭环。"""
    from api.v1.agent.router import _get_agent_status
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    try:
        entries = _get_agent_status(request, include_activities=True)
    except Exception:
        logger.warning("cc-activity 状态查询失败", exc_info=True)
        return {"online": False, "latest": None}
    # 优先本用户绑定设备（agent_id==user_id 旧模式或绑定映射），其次共享桥接
    entry = None
    for e in entries:
        caps = e.get("capabilities") or []
        if "claude_code" not in caps:
            continue
        if str(e.get("agent_id")) == str(uid):
            entry = e
            break
        if entry is None:
            entry = e
    if not entry:
        return {"online": False, "latest": None, "activities": []}
    acts = entry.get("activities") or []
    latest = acts[0] if acts else None
    payload = {
        "online": bool(entry.get("online")),
        "agent_name": entry.get("agent_name", ""),
        "latest": latest,
        "activities": acts[:5],  # v3.2 #38：终端观测右栏最近 5 条活动
    }
    if latest and latest.get("ts"):
        payload["age_s"] = max(0, int(time.time() - float(latest["ts"])))
    return payload


@router.get("/system-prompt")
async def get_system_prompt(request: Request):
    """助手设定（登录可见）：前端取回提示词——chat_system_prompt 为空时前端
    用内置默认；self_report_template 仅后台可改，模型 ID 运行时真值填充"""
    from config.settings import CHAT_SYSTEM_PROMPT, SELF_REPORT_TEMPLATE, CAPABILITY_NOTE
    return {
        "system_prompt": CHAT_SYSTEM_PROMPT,
        "self_report_template": SELF_REPORT_TEMPLATE,
        "capability_note": CAPABILITY_NOTE,
    }


@router.get("/context-usage")
async def context_usage(request: Request, sid: str = Query(..., min_length=1)):
    """上下文用量（2026-11-06）：会话将发给模型的内容 token 估算 vs 模型窗口
    ——前端聊天页头部指示器（Claude Code /context 风格）。
    口径与 /stream 组装对齐：system 提示 + 用户记忆 + 最近历史
    （主对话 60 条截断、小窗 200 条）；仅估内容列（META 思考段不计）。
    估算非精确计数（纯函数 token_estimate），展示百分比足够。"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    db = _get_db()
    _verify_session_owner(db, sid, uid)
    from db.session import ChatSession, AIChat
    from sqlalchemy import func
    from config.settings import CHAT_SYSTEM_PROMPT, DEFAULT_MODEL
    from yuanai_core.pure.token_estimate import estimate_tokens, model_context_window
    with db.session() as sess:
        row = sess.query(ChatSession).filter_by(session_id=sid).first()
        if not row:
            raise HTTPException(status_code=404, detail="会话不存在")
        is_main = bool(row.is_main)
        hist_limit = 60 if is_main else 200  # 与 /stream 截断口径一致
        total_cnt = sess.query(func.count(AIChat.id)).filter_by(session_id=sid).scalar() or 0
        contents = [c for (c,) in sess.query(AIChat.content)
                    .filter(AIChat.session_id == sid)
                    .order_by(AIChat.id.desc()).limit(hist_limit).all()]
    # system 提示 + 用户记忆（/stream 注入点同源）
    used = estimate_tokens(CHAT_SYSTEM_PROMPT or "")
    try:
        mem = db.get_user_memory(uid)
        if mem:
            used += estimate_tokens(mem)
    except Exception:
        pass
    used += sum(estimate_tokens(c or "") for c in contents)
    limit = model_context_window(DEFAULT_MODEL)
    return {"used": used, "limit": limit,
            "percent": round(min(used / limit * 100, 100), 1),
            "model": DEFAULT_MODEL, "history_capped": hist_limit,
            "truncated": total_cnt > hist_limit}


@router.get("/calls/stats")
async def agent_call_stats(request: Request):
    """通话统计（T30 P1-8，2026-12-01）：关系图数据源——agent_calls 按
    to_agent 聚合次数/总时长/最近通话/执行中数（只查自己，零通话也
    返回两个 agent 的 0 值）。
    注意：必须定义在 /calls/{session_id} 之前——FastAPI 按注册序匹配，
    放后面会被 {session_id} 当 session_id="stats" 吞掉。"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    db = _get_db()
    return {"agents": db.get_agent_call_stats(uid)}


@router.get("/calls/{session_id}")
async def session_calls(request: Request, session_id: str):
    """会话通话记录（T30 P0-2，2026-11-30）：主对话通话卡与 Agent View 的
    持久数据源——跨端/刷新后按 15s 轮询口径追平（真·推送挂账）。"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    db = _get_db()
    _verify_session_owner(db, session_id, uid)
    return {"calls": db.get_agent_calls(session_id)}


@router.get("/calls/by-agent/{agent}")
async def agent_calls(request: Request, agent: str):
    """某 agent 全部通话记录（T30 P1-7，2026-12-01）：Agent View 任务列表
    数据源——执行窗口一行一个通话任务（跨会话，只查自己）。"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    if agent not in ("claude", "automation"):
        raise HTTPException(status_code=400, detail="未知 agent")
    db = _get_db()
    return {"calls": db.get_agent_calls_by_agent(uid, agent)}


# ==================== T30 P1-9 agent 私有层记忆（2026-12-01，方案 §5.4） ====================
# 网页记忆页数据源；「/memory/agents」固定段必须定义在 /memory/{agent} 之前
# （FastAPI 按注册序匹配——放后面会被 {agent} 当 agent="agents" 吞掉，同
# /calls/stats 教训 lessons.md #20）

@router.get("/memory/agents")
async def agent_memory_overview(request: Request):
    """各 agent 私有层概览（记忆页分组头）：主题数/总大小/命中/最近更新"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from yuanai_core.agent_memory import stats
    return {"agents": stats(uid)}


@router.get("/memory/{agent}")
async def agent_memory_index(request: Request, agent: str):
    """某 agent 私有层：索引行 + 主题清单（含大小/命中统计）"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from yuanai_core.agent_memory import valid_agent, load_index, list_topics, AGENT_LABELS
    if not valid_agent(agent):
        raise HTTPException(status_code=400, detail="未知智能体")
    return {"agent": agent, "label": AGENT_LABELS[agent],
            "index": load_index(uid, agent), "topics": list_topics(uid, agent)}


@router.get("/memory/{agent}/{slug}")
async def agent_memory_topic(request: Request, agent: str, slug: str):
    """读主题正文（编辑抽屉）"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from yuanai_core.agent_memory import read_topic
    t = read_topic(uid, agent, slug)
    if t is None:
        raise HTTPException(status_code=404, detail="主题不存在")
    return t


class AgentMemoryWriteBody(BaseModel):
    text: str = ""


@router.put("/memory/{agent}/{slug}")
async def agent_memory_write(request: Request, agent: str, slug: str,
                             body: AgentMemoryWriteBody):
    """写/改主题（自动维护索引行与摘要；超 2000 字/索引超 200 行 400）"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from yuanai_core.agent_memory import write_topic
    r = write_topic(uid, agent, slug, body.text)
    if not r.get("ok"):
        raise HTTPException(status_code=400, detail=r.get("detail", "写入失败"))
    return r


@router.delete("/memory/{agent}/{slug}")
async def agent_memory_delete(request: Request, agent: str, slug: str):
    """删主题（删文件 + 索引行移除）"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from yuanai_core.agent_memory import delete_topic
    r = delete_topic(uid, agent, slug)
    if not r.get("ok"):
        raise HTTPException(status_code=404, detail=r.get("detail", "删除失败"))
    return r


@router.get("/approvals/pending")
async def approvals_pending(request: Request):
    """当前用户挂起审批数（T30 P1-6，2026-11-30）：侧栏智能体清单
    统筹行「待审批红点」数据源（10s 轮询口径，真·推送挂账）。"""
    uid = _get_user_id(request)
    if not uid:
        raise HTTPException(status_code=401, detail="未登录")
    from api.v1.chat.approvals import pending_count_for_user
    return {"count": pending_count_for_user(uid)}


class NewSessionRequest(BaseModel):
    title: str = Field("新对话", description="会话标题")
    # 多窗口 P0（2026-11-13）：执行窗口会话创建时打标（claude/automation）；
    # T53 加 feedback=问题反馈；白名单校验防脏值（超范围一律回落 chat）
    agent_kind: str = Field("chat", description="会话类型 chat/claude/automation/feedback")
    # T56（2026-12-09）：项目工作台——CC 会话归属项目（前端 CC 窗口按项目过滤；
    # 不归属/已归档的项目一律拒绝创建，防脏值）
    project_id: Optional[int] = Field(None, description="项目ID（CC 会话归属）")


@router.post("/demote-main")
async def demote_main(req: MessagesRequest, request: Request):
    """主对话降级为普通对话（2026-10-30 用户拍板）：不清消息不丢数据——
    当前主对话 is_main=0 保留全部历史成为普通会话，自动新建一条空主对话。"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, req.session_id, user_id)
        from db.session import ChatSession
        with db.session() as sess:
            cur = sess.query(ChatSession).filter_by(session_id=req.session_id).first()
            if not cur or not cur.is_main:
                raise HTTPException(status_code=400, detail="仅主对话可执行此操作")
            cur.is_main = 0
            sess.commit()
        new = db.ensure_main_session(user_id)
        from db.cache import clear_chat_cache
        clear_chat_cache(req.session_id)
        return {"ok": True, "new_session_id": new["session_id"]}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("主对话降级失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.post("/generate-title")
async def generate_session_title(req: MessagesRequest, request: Request):
    """自动生成对话昵称（2026-10-31 用户拍板：侧栏昵称「自动生成」按钮显式触发，
    覆盖任意当前标题；自动生成链路仍不覆盖手动重命名）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, req.session_id, user_id)
        msgs = db.get_chats(req.session_id)
        if len(msgs) < 2:
            raise HTTPException(status_code=400, detail="对话内容太少，先聊几句再生成昵称")
        from api.v1.chat.title_gen import generate_title
        updated = generate_title(req.session_id, msgs, force=True)
        if not updated:
            raise HTTPException(status_code=500, detail="昵称生成失败，请稍后重试")
        from db.cache import clear_chat_cache
        clear_chat_cache(req.session_id)
        from db.session import ChatSession
        with db.session() as sess:
            row = sess.query(ChatSession).filter_by(session_id=req.session_id).first()
            title = row.title if row else ""
        return {"ok": True, "title": title}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("生成昵称失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.post("/session/new")
async def new_session(req: NewSessionRequest, request: Request):
    """创建新会话（多窗口 P0：agent_kind 打标，白名单外回落 chat）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        if req.agent_kind not in ("chat", "claude", "automation", "feedback"):
            raise HTTPException(status_code=400, detail="会话类型不正确")
        # T56（2026-12-09）：CC 会话归属项目——项目必须存在、属于当前用户
        # 且未归档，否则拒绝（防脏值/越权）
        if req.project_id:
            proj = db.get_project(req.project_id, user_id)
            if not proj:
                raise HTTPException(status_code=404, detail="项目不存在")
            if proj.get("status") != "active":
                raise HTTPException(status_code=400, detail="项目已归档，无法在其下创建会话")
        result = db.create_session(title=req.title, user_id=user_id, agent_kind=req.agent_kind,
                                   project_id=req.project_id)
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error("创建会话失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.get("/sessions")
async def list_sessions(request: Request, own: bool = False, agent_kind: str = ""):
    """获取会话列表（管理员看全部，普通用户只看自己的）
    own=1（聊天侧栏专用）：一律只看当前用户的——否则 admin 侧栏会把
    其他用户的主对话也带📌显示（每用户一条主对话 → 侧栏出现多个置顶）。
    agent_kind（多窗口 P0）：侧栏切换器过滤——空=全部（旧客户端兼容）。"""
    try:
        db = _get_db()
        is_admin = getattr(request.state, "role", "") == "admin"
        if agent_kind and agent_kind not in ("chat", "claude", "automation", "feedback"):
            raise HTTPException(status_code=400, detail="会话类型不正确")
        if own:
            user_id = _get_user_id(request)
            limit = 50
        else:
            user_id = None if is_admin else _get_user_id(request)
            limit = 200 if is_admin else 50
        # 惰性自动归档（2026-10-30）：非主对话 N 天未更新 → 进回收站（单条 UPDATE）
        from config.settings import AUTO_ARCHIVE_DAYS
        try:
            db.auto_archive_inactive(AUTO_ARCHIVE_DAYS)
        except Exception as e:
            logger.warning("自动归档失败（不影响列表）: %s", e)
        sessions = db.get_sessions(user_id=user_id, limit=limit, agent_kind=agent_kind or "")
        # 管理员补充用户名和消息数（侧栏 own=1 无需补充）
        if is_admin and not own:
            from db.session import User, ChatSession, AIChat
            from sqlalchemy import func
            with db.session() as sess:
                sids = [s["session_id"] for s in sessions]
                # 消息数
                msg_counts = dict(
                    sess.query(AIChat.session_id, func.count(AIChat.id))
                    .filter(AIChat.session_id.in_(sids))
                    .group_by(AIChat.session_id).all()
                )
                # user_id 映射
                uid_map = dict(
                    sess.query(ChatSession.session_id, ChatSession.user_id)
                    .filter(ChatSession.session_id.in_(sids)).all()
                )
                uids = list(set(uid_map.values()))
                user_map = {}
                if uids:
                    user_map = dict(
                        sess.query(User.id, User.username)
                        .filter(User.id.in_(uids)).all()
                    )
                for s in sessions:
                    s["message_count"] = msg_counts.get(s["session_id"], 0)
                    uid = uid_map.get(s["session_id"])
                    s["username"] = user_map.get(uid, "-") if uid else "-"
        return sessions
    except HTTPException:
        raise
    except Exception as e:
        logger.error("获取会话列表失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.delete("/session/{session_id}")
async def delete_session(session_id: str, request: Request):
    """删除会话 = 移入回收站（2026-10-30 软删除，可恢复）。
    主对话（is_main）不可删除——降级为普通对话后再删。"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, session_id, user_id)
        from db.session import ChatSession
        with db.session() as sess:
            cur = sess.query(ChatSession).filter_by(session_id=session_id).first()
            if cur and cur.is_main:
                raise HTTPException(status_code=400, detail="主对话不可删除（可先转为普通对话）")
        db.delete_session(session_id)
        # 清除消息缓存（2026-10-19：此前 TTL 内仍可读已删除对话）
        from db.cache import clear_chat_cache
        clear_chat_cache(session_id)
        return {"deleted": session_id, "message": "已移入回收站（可恢复）"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("删除会话失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.get("/trash")
async def list_trash(request: Request):
    """回收站列表（2026-10-30）：进入时惰性清理超期会话（RECYCLE_RETENTION_DAYS）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        from config.settings import RECYCLE_RETENTION_DAYS
        db.purge_expired_trash(RECYCLE_RETENTION_DAYS)
        return db.list_trash(user_id)
    except Exception as e:
        logger.error("回收站列表失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.post("/trash/{session_id}/restore")
async def restore_session(session_id: str, request: Request):
    """回收站恢复：deleted_at 置空，会话回到列表（历史消息原样保留）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, session_id, user_id)
        if not db.restore_session(session_id):
            raise HTTPException(status_code=404, detail="会话不在回收站中")
        return {"ok": True, "message": "已恢复会话"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("恢复会话失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.delete("/trash/{session_id}")
async def purge_session(session_id: str, request: Request):
    """回收站彻底删除（级联消息/反馈/记忆游标，不可恢复）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, session_id, user_id)
        if not db.purge_session(session_id):
            raise HTTPException(status_code=404, detail="会话不在回收站中")
        return {"ok": True, "message": "已彻底删除"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("彻底删除会话失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


class RenameSessionRequest(BaseModel):
    session_id: str
    title: str = Field("", max_length=80)


@router.post("/rename-session")
async def rename_session(req: RenameSessionRequest, request: Request):
    """会话手动重命名（U2 通用体验 2026-10-25）：用户改名后的标题
    _is_auto_title 判定不再命中 → /chat/save 的自动标题不会覆盖"""
    try:
        title = req.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="标题不能为空")
        if len(title) > 50:
            raise HTTPException(status_code=400, detail="标题最多 50 字")
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, req.session_id, user_id)
        from db.session import ChatSession
        sess = db.Session()
        try:
            sess.query(ChatSession).filter_by(session_id=req.session_id).update({"title": title})
            sess.commit()
        finally:
            sess.close()
        from db.cache import clear_chat_cache
        clear_chat_cache(req.session_id)
        return {"renamed": req.session_id, "title": title}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("重命名会话失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.post("/messages")
async def get_messages(req: MessagesRequest, request: Request):
    """获取指定会话的消息"""
    try:
        session_id = req.session_id
        # 会话归属校验（2026-10-19 安全收口：此前已知 session_id 即可读他人对话）
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, session_id, user_id)
        # 先查 Redis 缓存
        from db.cache import get_cached_chat_messages
        cached = get_cached_chat_messages(session_id)
        if cached is not None:
            return cached
        # 缓存未命中，查数据库
        messages = db.get_chats(session_id)
        # 写入缓存（包括空列表，避免反复查库）
        from db.cache import cache_chat_messages
        cache_chat_messages(session_id, messages)
        return messages
    except HTTPException:
        raise
    except Exception as e:
        logger.error("获取消息失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.get("/followups/{session_id}")
async def get_followups(session_id: str, request: Request):
    """追问预测后置（T33-C4，2026-12-03）：done 前串行 LLM 调用最长 12s 拖住
    loading——改为前端 done 后异步拉取本端点，用会话最后一条 AI 回复预测 3 个
    追问（复用 _followup_suggestions 本体）。旧 SSE suggestions 事件分支保留
    一个发布周期兼容混合版本。任何异常静默返回空。"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, session_id, user_id)
        messages = db.get_chats(session_id) or []
        last_text = ""
        for m in reversed(messages):
            role = m.get("role") if isinstance(m, dict) else getattr(m, "role", "")
            if role == "assistant":
                last_text = str(m.get("content") or "") if isinstance(m, dict) \
                    else str(getattr(m, "content", "") or "")
                break
        items = await _followup_suggestions(last_text)
        return {"items": items}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("追问预测失败: %s", e)
        return {"items": []}


async def _persist_orphan_turn(req: ChatRequest, user_id: int, assistant_text: str) -> None:
    """断连兜底落库（T46，2026-12-07 用户诉求「切换页面时 AI 也应异步生成」）：
    生成完成但 done 帧未送达客户端（中继已死）时，本轮 user+assistant 两行整体保存——
    客户端不会保存（它没收到 done），这里兜底；用户回来刷新/openSession 即见。

    幂等设计（防重复保存）：
    1. msg_id = 确定性哈希（session|turn|prompt）——同一轮重复保存按 id 跳过；
    2. 尾部指纹守卫——会话尾部已是「同 prompt 的 user 行 + 其后 assistant 行」时
       跳过（该轮已保存过）。残余竞态：兜底先落库、客户端保存晚到（客户端 id 是
       uuid 无法对齐）可能重复一轮——仅 #28 重试叠加时序才会出现，概率极低可接受。"""
    session_id = getattr(req, "session_id", "") or ""
    prompt = req.prompt or ""
    if not session_id or not user_id:
        return
    try:
        import hashlib
        from sqlalchemy.sql import func
        from sqlalchemy.exc import IntegrityError
        from db.session import AIChat, ChatSession
        from db.cache import clear_chat_cache
        from yuanai_core.core.message import text_of
        db = _get_db()
        with db.session() as sess:
            try:
                _row = sess.query(ChatSession).filter_by(session_id=session_id).first()
                if not _row:
                    return  # 会话不存在（异常输入）不落孤儿行
                # turn = 会话现有 user 行数 + 1——assign_turns 只按传入列表计数，
                # 孤儿保存只传 2 行会得 turn=1，必须显式算全局 turn
                turn = (sess.query(AIChat).filter(
                    AIChat.session_id == session_id, AIChat.role == "user").count()) + 1
                # 尾部指纹守卫（幂等设计 2）
                tail = sess.query(AIChat).filter(
                    AIChat.session_id == session_id).order_by(AIChat.id.desc()).limit(2).all()
                if (len(tail) >= 2 and tail[0].role == "assistant"
                        and tail[1].role == "user"
                        and text_of(tail[1].content or "").strip() == prompt.strip()):
                    return
                _base = hashlib.sha1(f"{session_id}|{turn}|{prompt}".encode("utf-8")).hexdigest()[:16]
                msgs = [
                    {"role": "user", "content": prompt, "sender": "user", "turn": turn,
                     "images": req.images or [], "msg_id": "s" + _base},
                    {"role": "assistant", "content": assistant_text or _SAFE_ERROR,
                     "sender": "orchestrator", "turn": turn, "msg_id": "a" + _base},
                ]
                existing = {mid for (mid,) in sess.query(AIChat.msg_id).filter(
                    AIChat.session_id == session_id, AIChat.msg_id.isnot(None)).all()}
                count = 0
                for msg in msgs:
                    mid = msg.get("msg_id")
                    if mid in existing:
                        continue
                    existing.add(mid)
                    try:
                        with sess.begin_nested():
                            sess.add(_build_ai_chat(session_id, msg))
                            sess.flush()  # savepoint 内立即落 insert——唯一索引冲突在此暴露
                    except IntegrityError:
                        continue
                    count += 1
                if count:
                    sess.query(ChatSession).filter_by(session_id=session_id).update(
                        {"update_time": func.now()})
                    sess.commit()
                    clear_chat_cache(session_id)
                    # T54（2026-12-09）：断连兜底落库同样过自动审核——断线前发的
                    # 违规内容照常举报+分级冻结（确定性 msg_id 幂等防重复）
                    _moderate_and_act(db, user_id, session_id, "s" + _base, prompt)
                    logger.info("断连兜底落库 (user=%s, session=%s, turn=%s, msgs=%s)",
                                user_id, session_id, turn, count)
            finally:
                sess.close()
    except Exception:
        # 兜底保存失败不得影响主链路（生成已完成、响应已结束）
        logger.error("断连兜底落库异常 (user=%s, session=%s)", user_id,
                     getattr(req, "session_id", ""), exc_info=True)


def _build_ai_chat(session_id: str, msg: dict):
    """构建一条 ai_chat 记录（#30 抽取：增量 upsert 与全量替换共用）"""
    from db.session import AIChat
    record = AIChat(
        session_id=session_id, role=msg["role"], content=msg["content"],
        sender=msg.get("sender") or ("user" if msg["role"] == "user" else "orchestrator"),
        recipient=msg.get("recipient") or "",
        turn=msg.get("turn") or 0,
        type=msg.get("type") or "chat",
        # C5（2026-10-29）：AI 生成内容落库标识（《标识办法》第 7 条存储要求）
        aigc=1 if msg["role"] == "assistant" else 0,
        msg_id=msg.get("msg_id") or None,
    )
    if msg.get("images"):
        # data: URL 是新的需要保存；/api/v1/chat/image/ 是已保存的跳过
        saved = []
        for img in msg["images"]:
            if isinstance(img, str) and img.startswith("/api/v1/"):
                saved.append(img)  # 已经是文件 URL
            else:
                saved.append(_save_chat_image(session_id, img))
        record.images = json.dumps(saved, ensure_ascii=False)
    return record


@router.post("/save")
async def save_messages(req: SaveMessagesRequest, request: Request):
    """保存对话到数据库（先删旧记录，再批量插入，避免重复）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, req.session_id, user_id)

        # 多窗口 P0（2026-11-13）：执行窗口会话（claude/automation）是执行日志——
        # 不进记忆折叠/自动整理、AI 自动标题不适用（标题保持用户命名）
        from db.session import ChatSession
        _sess_kind = "chat"
        with db.session() as _s:
            try:
                _row = _s.query(ChatSession).filter_by(session_id=req.session_id).first()
                _sess_kind = (_row.agent_kind or "chat") if _row else "chat"
            finally:
                _s.close()
        is_chat_kind = _sess_kind == "chat"

        from db.session import AIChat, AIChatFeedback
        with db.session() as sess:
            try:
                # #30 消息 id（2026-11-14）：全带 msg_id → 增量 upsert + 显式删除
                # （防「旧快照晚到覆盖新消息」竞态——不再全量替换，未知消息不动）；
                # 部分/全无 id（旧客户端）→ 旧全量替换兼容路径
                has_ids = bool(req.messages) and all(m.get("msg_id") for m in req.messages)
                count = 0
                new_user_msgs = []   # T54：本轮新落库的用户消息（保存后过自动审核）
                if has_ids:
                    # 信封落列：turn 兜底补齐（新消息无 turn 时按 user 计数推导）
                    from yuanai_core.core.message import assign_turns, text_of
                    assign_turns(req.messages)
                    existing = {mid for (mid,) in sess.query(AIChat.msg_id).filter(
                        AIChat.session_id == req.session_id,
                        AIChat.msg_id.isnot(None)).all()}
                    # 显式删除（编辑重发截断：前端传入被截断消息的 id）
                    if req.deleted_ids:
                        sess.query(AIChat).filter(
                            AIChat.session_id == req.session_id,
                            AIChat.msg_id.in_(req.deleted_ids),
                        ).delete(synchronize_session=False)
                    # 插入新消息（消息内容不可变——已存在的 id 跳过，幂等）；
                    # 0035 唯一索引后并发保存可能撞索引——savepoint 兜底跳过重复行
                    from sqlalchemy.exc import IntegrityError
                    for msg in req.messages:
                        mid = msg.get("msg_id")
                        if mid in existing:
                            continue
                        existing.add(mid)
                        try:
                            with sess.begin_nested():
                                sess.add(_build_ai_chat(req.session_id, msg))
                                sess.flush()  # savepoint 内立即落 insert——索引冲突在此暴露
                        except IntegrityError:
                            logger.warning("save 并发重复 id，唯一索引兜底跳过: %s", mid)
                            continue
                        count += 1
                        if msg.get("role") == "user":
                            new_user_msgs.append((mid, text_of(msg.get("content"))))
                else:
                    # 旧客户端兼容：全量替换（先删旧记录再批量插入）
                    sess.query(AIChat).filter_by(session_id=req.session_id).delete()
                    # 同步清理孤儿点赞：消息被截断后，下标超出新消息范围的反馈行一并删除
                    sess.query(AIChatFeedback).filter(
                        AIChatFeedback.session_id == req.session_id,
                        AIChatFeedback.message_index >= len(req.messages),
                    ).delete(synchronize_session=False)
                    # 信封落列：turn 兜底补齐（旧客户端无信封时按 user 计数推导）
                    from yuanai_core.core.message import assign_turns
                    assign_turns(req.messages)
                    for msg in req.messages:
                        sess.add(_build_ai_chat(req.session_id, msg))
                        count += 1
                # 更新会话：标题按需、update_time 每次必刷（会话列表按最后活跃排序依赖此字段）
                from db.session import ChatSession
                from sqlalchemy.sql import func
                chat_update = {"update_time": func.now()}
                # C AI 会话标题：仅当现标题仍是自动标题（空/新对话/首条截断）才覆盖，
                # AI 已生成的标题不被后续消息的自动标题压掉
                if req.title and is_chat_kind:
                    from api.v1.chat.title_gen import _is_auto_title
                    from yuanai_core.core.message import text_of
                    cur = sess.query(ChatSession).filter_by(session_id=req.session_id).first()
                    first_user = ""
                    for m in req.messages or []:
                        if m.get("role") == "user":
                            first_user = text_of(m.get("content")).strip()
                            break
                    if cur and _is_auto_title(cur.title, first_user):
                        chat_update["title"] = req.title
                sess.query(ChatSession).filter_by(session_id=req.session_id).update(chat_update)
                sess.commit()
            except Exception:
                sess.rollback()
                raise
        from db.cache import clear_chat_cache
        clear_chat_cache(req.session_id)

        # T54（2026-12-09）AI 自动审核：本轮新落库的用户消息分级扫描——
        # 已存在消息按 id 跳过不重扫（幂等）；审核异常静默不影响保存链路
        for _mid, _text in new_user_msgs:
            _moderate_and_act(db, user_id, req.session_id, _mid, _text)

        # 记忆折叠/自动整理/AI 标题生成（fire-and-forget）：仅对话窗口会话——
        # 执行窗口是执行日志非用户事实（多窗口 P0，2026-11-13）
        if is_chat_kind:
            # 记忆折叠触发：超阈值才真正入队；任何异常不影响保存
            try:
                from api.v1.chat.memory_fold import maybe_schedule_memory_fold
                maybe_schedule_memory_fold(
                    req.session_id, user_id, len(req.messages),
                    sum(len(m.get("content") or "") for m in req.messages),
                )
            except Exception:
                logger.warning("记忆压缩调度失败（不影响保存）", exc_info=True)

            # 记忆定期自动整理触发（2026-10-25）：Redis 间隔节流 +
            # 条目数阈值；模型重写清单合并重复/清理过时，系统写回（与折叠同挂点）
            try:
                from api.v1.chat.memory_organize import maybe_schedule_memory_organize
                maybe_schedule_memory_organize(user_id)
            except Exception:
                logger.warning("记忆自动整理调度失败（不影响保存）", exc_info=True)

            # 会话标题 AI 生成：仅当标题仍是自动标题时触发一次
            try:
                from api.v1.chat.title_gen import maybe_generate_title
                maybe_generate_title(req.session_id, req.messages)
            except Exception:
                logger.warning("标题生成调度失败（不影响保存）", exc_info=True)

            # 对话沉淀候选区（T6-P1，2026-11-21）：对话后生成候选笔记
            # （写回提案制——AI 永不直写正文）；护栏同折叠 worker
            try:
                from api.v1.chat.candidate_worker import maybe_schedule_candidate
                maybe_schedule_candidate(
                    req.session_id, user_id, len(req.messages),
                    sum(len(m.get("content") or "") for m in req.messages),
                )
            except Exception:
                logger.warning("候选生成调度失败（不影响保存）", exc_info=True)

        return {"saved": count}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("保存消息失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.post("/feedback")
async def set_message_feedback(req: FeedbackRequest, request: Request):
    """点赞/点踩一条 AI 消息（按会话内消息下标定位；liked/disliked 三态互斥）

    服务端归一：liked=True → 赞 1 踩 0；disliked=True → 赞 0 踩 1；
    其余（含两者皆 false/None）→ 两态皆 0（取消）。
    旧客户端只发 liked 的行为完全不变。
    """
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, req.session_id, user_id)

        liked = 1 if req.liked is True else 0
        disliked = 1 if (req.disliked is True and not liked) else 0

        from db.session import AIChatFeedback
        with db.session() as sess:
            try:
                # #30：按 message_id 定位优先，回落 message_index（旧客户端兼容）
                if req.message_id:
                    row = sess.query(AIChatFeedback).filter_by(
                        session_id=req.session_id, message_id=req.message_id,
                    ).first()
                else:
                    row = sess.query(AIChatFeedback).filter_by(
                        session_id=req.session_id, message_index=req.message_index,
                    ).first()
                if row:
                    row.liked = liked
                    row.disliked = disliked
                    row.user_id = user_id
                else:
                    sess.add(AIChatFeedback(
                        session_id=req.session_id,
                        message_index=req.message_index,
                        message_id=req.message_id,
                        liked=liked,
                        disliked=disliked,
                        user_id=user_id,
                    ))
                sess.commit()
            except Exception:
                sess.rollback()
                raise
        return {"ok": True, "liked": bool(liked), "disliked": bool(disliked)}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("保存消息反馈失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)


@router.get("/feedback")
async def get_message_feedback(request: Request, session_id: str = Query(..., min_length=1, description="会话 ID")):
    """获取会话内所有消息的反馈状态，返回 {消息下标: {liked, disliked}}（两态皆 0 的不返回）"""
    try:
        db = _get_db()
        user_id = _get_user_id(request)
        _verify_session_owner(db, session_id, user_id)

        from db.session import AIChatFeedback
        with db.session() as sess:
            rows = sess.query(AIChatFeedback).filter_by(session_id=session_id).all()
            # #30：有 message_id 的行按 id 作键（消息增删后不错位），旧数据回落下标键
            out = {}
            for r in rows:
                if not (r.liked or r.disliked):
                    continue
                key = r.message_id or str(r.message_index)
                out[key] = {"liked": bool(r.liked), "disliked": bool(r.disliked)}
            return out
    except HTTPException:
        raise
    except Exception as e:
        logger.error("获取消息反馈失败: %s", e)
        raise HTTPException(status_code=500, detail=_SAFE_ERROR)
