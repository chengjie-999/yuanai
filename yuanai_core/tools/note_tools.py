TOOL_CATEGORY = "knowledge"

"""笔记工具（T59 生成笔记闭环，2026-12-10 用户立项「生成笔记」）：
- get_note_content：只读——AI 修改笔记前先读全文（title 精确匹配，未命中给相近标题）
- create_note：AI 生成笔记（归属「收件箱」星球，source=ai；html/svg/mermaid
  围栏块原样保留，笔记页与消息同口径直渲 T32）
- update_note：AI 按用户要求修改笔记（title 定位 → 全文替换 → 索引重建 → AI 字段刷新）

双路径与 user_memory 同口径：云端进程直连 DB；本地 Agent（远程云端）无
云端库 → 返回人话错误（笔记操作请在网页端对话进行）。护栏：标题/正文长度
上限（全链路截断纪律）；gate 登记：get_note_content=L0、create/update=L1。
"""

import json
import logging

from langchain_core.tools import tool
from yuanai_core.rag import current_user_id

logger = logging.getLogger(__name__)

_MAX_TITLE = 80      # 标题截断上限（字）
_MAX_CONTENT = 20000  # 正文上限（字）——超限拒绝，让模型缩短重试（不静默截断丢内容）
_MAX_READ = 12000    # 读取回传上限（字）——超限截断并提示（防塞满上下文）


def _uid() -> int:
    return current_user_id.get() or 0


def _direct_ok() -> tuple:
    """双路径判定：云端进程（或本地联调）→ (True, db)；本地 Agent 远程云端 → (False, 错误信息)"""
    from yuanai_core.tools._agent_remote import is_remote_agent

    if is_remote_agent():
        return False, "笔记操作需在网页端对话中进行（本地 Agent 无云端知识库直连通道）"
    try:
        from db.session import get_db
        return True, get_db()
    except Exception as e:
        logger.warning("笔记直连不可用: %s", type(e).__name__)
        return False, f"笔记服务暂不可用（{type(e).__name__}）"


def _resolve_inbox(db, uid: int) -> int:
    """收件箱星球按名查找，不存在则创建（与 api/v1/planet/store._resolve_planet 同口径，
    内联实现避免 yuanai_core → api 反向依赖）"""
    for p in db.list_planets(uid):
        if p.get("name") == "收件箱":
            return p["id"]
    return db.create_planet(uid, "收件箱")["id"]


def _similar_titles(db, uid: int, query: str) -> list:
    """标题包含 query 的本人笔记标题（防 AI 记错标题无法定位），≤8 条"""
    q = query.strip().lower()
    if not q:
        return []
    out = []
    for n in db.list_notes(uid):
        if q in str(n.get("title") or "").lower():
            out.append(n["title"])
        if len(out) >= 8:
            break
    return out


def _schedule_fields(uid: int, nid: int) -> None:
    """AI 字段自动填充（fire-and-forget，异常全吞——展示层派生字段不影响主链路）"""
    try:
        from api.v1.planet.note_fields import maybe_schedule_note_fields
        maybe_schedule_note_fields(uid, nid)
    except Exception:
        pass


def _reindex(db, uid: int, pid: int, mid: int, content: str) -> None:
    """挂导图的笔记更新后重建检索索引（与 api/v1/planet/store.index_note 同口径，内联
    避免 yuanai_core → api 反向依赖；失败静默——检索降级不影响笔记本体）"""
    try:
        from yuanai_core.rag import _flatten_tree, add_source_chunks, remove_source
        from yuanai_core.pure.mindmap_parser import parse_mindmap_markdown

        src = f"planet:{uid}:{pid}:{mid}:note"
        tree = parse_mindmap_markdown(content)
        chunks = _flatten_tree(tree, folder=src, user_id=uid)
        remove_source(src, user_id=uid)
        if chunks:
            add_source_chunks(chunks)
    except Exception as e:
        logger.warning("笔记 %s 索引重建失败（降级不影响使用）: %s", mid, e)


def _note_to_json(title: str, content: str, extra: dict = None) -> str:
    """工具回传统一 JSON（前端 ToolCallCard 识别渲染「已生成/已修改」卡）"""
    out = {"ok": True, "title": title, **extra}
    # 正文截断回传：工具结果是给模型看的，不回全文（读取有 get_note_content）
    return json.dumps(out, ensure_ascii=False)


@tool
def get_note_content(title: str) -> str:
    """读取用户知识星球里的一篇笔记全文（修改笔记前必须先读——用户说「把 XX 笔记改成…」
    时，先调本工具拿到当前内容再改）。title：笔记标题（精确匹配；记不清时传关键词，
    返回相近标题列表供确认）。"""
    uid = _uid()
    if not uid:
        return "未登录，无法操作个人知识星球"
    ok, db = _direct_ok()
    if not ok:
        return db  # 人话错误信息
    t = (title or "").strip()
    if not t:
        return "请提供笔记标题"
    note = db.find_note_by_title(uid, t)
    if not note:
        similar = _similar_titles(db, uid, t)
        if similar:
            return "没有标题完全为「%s」的笔记。相近标题：%s" % (t, "、".join(similar))
        return "没有找到标题为「%s」的笔记（在 /chat/planet 可查看你的全部笔记）" % t
    full = db.get_note(note["id"], uid)
    content = str(full.get("content") or "") if full else ""
    if len(content) > _MAX_READ:
        content = content[:_MAX_READ] + "\n\n……（笔记过长，已截断显示前 %d 字）" % _MAX_READ
    return json.dumps({"ok": True, "title": note["title"], "content": content}, ensure_ascii=False)


@tool
def create_note(title: str, content: str) -> str:
    """在用户知识星球生成一篇笔记（归属「收件箱」星球）。
    调用时机：用户说「生成笔记/记个笔记/把这记下来/存成笔记」等明确要求，或用户
    认可你建议后生成。title：简短标题（≤80 字）。content：完整 markdown 正文——
    对话中产生的 html/svg/mermaid 图表用围栏块（```html / ```svg / ```mermaid）原样
    保留（笔记页与聊天同口径渲染）；结构清晰、可用 [[标题]] 链接其他笔记。
    生成成功返回笔记标题，回复用户时告知已保存、可在知识星球查看。"""
    uid = _uid()
    if not uid:
        return "未登录，无法操作个人知识星球"
    ok, db = _direct_ok()
    if not ok:
        return db
    t = (title or "").strip() or "未命名笔记"
    if len(t) > _MAX_TITLE:
        t = t[:_MAX_TITLE]
    c = (content or "").strip()
    if not c:
        return "笔记正文为空，请提供要记录的内容"
    if len(c) > _MAX_CONTENT:
        return "正文过长（%d 字，上限 %d 字）：请精简后重试，或分拆成多篇笔记" % (len(c), _MAX_CONTENT)
    try:
        pid = _resolve_inbox(db, uid)
        nid = db.add_note(uid, pid, 0, t, c, source="ai", model="note_tool")
    except Exception as e:
        logger.error("create_note 落库失败: %s", e, exc_info=True)
        return "笔记保存失败，请稍后重试"
    _schedule_fields(uid, nid)
    return _note_to_json(t, c, {"note_id": nid, "planet_id": pid,
                                "message": "已保存到知识星球「收件箱」，可继续修改内容或调整归属"})


@tool
def update_note(title: str, content: str) -> str:
    """按用户要求修改知识星球里的一篇笔记。调用时机：用户说「把 XX 笔记改成…/
    在 XX 笔记里补充…/更新 XX 笔记」等。title：笔记标题（须与现有笔记精确一致；
    不确定时先调 get_note_content 确认）。content：修改后的完整正文（不是增量——
    先读原笔记，在其基础上改好后全文提交）；html/svg/mermaid 围栏块原样保留。"""
    uid = _uid()
    if not uid:
        return "未登录，无法操作个人知识星球"
    ok, db = _direct_ok()
    if not ok:
        return db
    t = (title or "").strip()
    c = (content or "").strip()
    if not t or not c:
        return "请同时提供笔记标题与修改后的完整内容"
    if len(c) > _MAX_CONTENT:
        return "正文过长（%d 字，上限 %d 字）：请精简后重试" % (len(c), _MAX_CONTENT)
    note = db.find_note_by_title(uid, t)
    if not note:
        similar = _similar_titles(db, uid, t)
        if similar:
            return "没有标题完全为「%s」的笔记。相近标题：%s——请先调 get_note_content 确认标题" % (
                t, "、".join(similar))
        return "没有找到标题为「%s」的笔记，无法修改" % t
    try:
        ok_upd = db.update_note(note["id"], uid, content=c, source="ai")
    except Exception as e:
        logger.error("update_note 落库失败: %s", e, exc_info=True)
        return "笔记修改保存失败，请稍后重试"
    if not ok_upd:
        return "笔记修改未生效，请稍后重试"
    if note.get("map_id"):
        _reindex(db, uid, note["planet_id"], note["map_id"], c)
    _schedule_fields(uid, note["id"])
    return _note_to_json(t, c, {"note_id": note["id"], "planet_id": note["planet_id"],
                                "message": "已按你的要求更新，可在知识星球查看最新内容"})
