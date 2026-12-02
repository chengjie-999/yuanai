"""对话沉淀候选区生成链 — /chat/save 后 fire-and-forget（T6-P1，2026-11-21；
设计 plans/planet-candidates-2026-11.md）

AI 写回提案制：对话后 AI 生成候选笔记（标题/摘要/建议归属/来源引用）落
candidate_notes（pending），人确认才晋升星球笔记——AI 永不直写人的正文。

- maybe_schedule_candidate：请求内零成本预筛（开关 + 阈值 + Redis 节流
  每会话每日一次 + in-flight 防重），异常全吞绝不拖慢 /chat/save
- run_candidate_gen：工作线程执行体（同步可测）：读最近会话消息（含 msg_id）
  → 每日限额 → LLM 出 JSON → add_candidate_note；LLM 异常/空输出静默跳过
- 护栏同折叠 worker：会话条数 ≥N 或字数阈值才调 LLM、每用户每日 ≤N 条候选
"""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=1)
_inflight: set = set()
_inflight_lock = threading.Lock()

# 提示词：输出 JSON（title/summary/suggest_planet/source_refs）；来源引用带
# 消息 id（#30 已落地）——前端「查看来源」点回对话 /chat?sid=
# T32（2026-12-02 人话化）：summary 为渲染友好的轻量 markdown（前端会渲染，
# 不是给人看源码）；按内容类型配 1-2 张图（表格/mermaid/html）——智能体与人
# 的交流以人看得懂的形式体现：文字 → 图 →（未来）视频
_PROMPT = """你是「知识星球」笔记助理。阅读下面这段对话，判断其中是否沉淀出了
值得长期保留的知识（结论/方法/事实/决定），有则生成一条候选笔记，没有则输出
{"skip": true}。注意：纯闲聊、简单问答、寒暄、与常识重复的内容一律 skip，
宁缺毋滥。

要求：
1. title：一句话标题（≤30 字）
2. summary：候选笔记正文（150-350 字）。用轻量 markdown 书写（前端会渲染成
   排版好的页面，读者看不到符号）：结构克制——标题最多两级、要点用列表、
   适度加粗关键词，不要堆砌符号
3. 配图（按内容类型给 1-2 张，正文与图相辅相成）：
   - 有数据/对比/清单 → 用 markdown 表格呈现（会渲染成表格并支持一键图表化）
   - 有流程/关系/步骤 → 写一个 ```mermaid 代码块，只用 flowchart TD 或 LR、
     sequenceDiagram、pie 三种语法，节点文字简短，确保语法简单可靠
   - 有交互/可视化内容 → 可写一个 ```html 代码块（会渲染成页面，可选）
   - 纯文字就能说清的内容不强行配图
4. suggest_planet：建议归属的星球名（1-5 字；无明确主题给「收件箱」）
5. source_refs：数组，引用支撑本笔记的关键消息 id（从下方消息行的 [id] 取，
   只引确实支撑结论的，1-5 个）

只输出 JSON（不要代码块标记）：
{{"skip": false, "title": "...", "summary": "...", "suggest_planet": "...",
  "source_refs": ["..."]}}

对话（最近消息，格式 [id] 角色: 内容）：
{transcript}"""


def maybe_schedule_candidate(session_id: str, user_id: int,
                             msg_count: int = None, total_chars: int = None) -> bool:
    """请求内预筛 + 入队。msg_count=None（语音挂点）→ 跳过预筛直接入队，
    工作线程复检。返回是否已调度。"""
    try:
        from config.settings import (CANDIDATE_ENABLED, CANDIDATE_TRIGGER_MSGS,
                                     CANDIDATE_TRIGGER_CHARS)
        if not CANDIDATE_ENABLED or not user_id or not session_id:
            return False
        if msg_count is not None:
            if msg_count < CANDIDATE_TRIGGER_MSGS and (total_chars or 0) < CANDIDATE_TRIGGER_CHARS:
                return False
        # Redis 节流：每会话每日只生成一次（防多端重复 save 重复烧 LLM）
        try:
            from db.redis_client import get_redis
            from datetime import datetime
            key = f"cand_gen:{user_id}:{session_id}:{datetime.now():%Y%m%d}"
            if get_redis().set(key, "1", nx=True, ex=86400) is not True:
                return False
        except Exception:
            pass
        with _inflight_lock:
            if session_id in _inflight:
                return False
            _inflight.add(session_id)
        try:
            _executor.submit(_guarded, session_id, user_id, msg_count, total_chars)
            return True
        except Exception as e:
            logger.warning("候选生成任务提交失败: %s", e)
            with _inflight_lock:
                _inflight.discard(session_id)
            return False
    except Exception:
        return False


def run_candidate_gen(session_id: str, user_id: int,
                      msg_count: int = None, total_chars: int = None) -> dict:
    """工作线程执行体（同步，可测试）。返回 {"generated": id} 或
    {"skipped": reason}。LLM 异常/空输出静默跳过（对话不受影响）。"""
    from config.settings import (CANDIDATE_MODEL, CANDIDATE_TRIGGER_MSGS,
                                 CANDIDATE_TRIGGER_CHARS, CANDIDATE_INPUT_MAX_CHARS,
                                 CANDIDATE_DAILY_MAX, CANDIDATE_TIMEOUT_S)
    from db.session import get_db

    db = get_db()

    # 1) 复检（调用方未预筛时）：阈值不满足直接跳过
    if msg_count is None:
        stats = db.get_session_stats(session_id)
        msg_count, total_chars = stats["msg_count"], stats["total_chars"]
    if msg_count < CANDIDATE_TRIGGER_MSGS and (total_chars or 0) < CANDIDATE_TRIGGER_CHARS:
        return {"skipped": "below_threshold"}

    # 1.5) 同会话 pending 未清不再生成（T32，2026-12-02 频率整改）：
    # 人还没处理完该会话的候选就不堆新的——防候选区堆积
    try:
        if db.list_candidate_notes(user_id, "pending", 1, session_id):
            return {"skipped": "pending_unresolved"}
    except Exception:
        pass

    # 2) 每日限额（Redis 计数；Redis 故障宽松放行）
    if CANDIDATE_DAILY_MAX > 0:
        try:
            from api.v1.db_helpers import check_daily_quota
            if not check_daily_quota(f"cand:{user_id}", CANDIDATE_DAILY_MAX):
                return {"skipped": "daily_quota_exceeded"}
        except Exception:
            pass

    # 3) 读最近消息（含 msg_id 供来源引用）→ 组装 transcript
    msgs = db.get_chats(session_id)
    if not msgs:
        return {"skipped": "no_material"}
    lines, chars = [], 0
    for m in reversed(msgs[-20:]):
        role = "用户" if m.get("role") == "user" else (m.get("sender") or "小元")
        body = str(m.get("content") or "").replace("\n", " ").strip()
        if not body:
            continue
        if chars + len(body) > CANDIDATE_INPUT_MAX_CHARS:
            break
        lines.append(f"[{m.get('msg_id', '?')[:8]}] {role}: {body[:500]}")
        chars += len(body)
    if not lines:
        return {"skipped": "no_material"}
    transcript = "\n".join(reversed(lines))

    # 4) LLM 生成（硬超时线程池 + 异常全吞——与 memory_fold 同款）
    from yuanai_core.core.lc import get_llm
    llm = get_llm(CANDIDATE_MODEL, reasoning=False, temperature=0.3,
                  timeout=CANDIDATE_TIMEOUT_S, usage_purpose="candidate_gen")
    system = ("你是知识沉淀助手。严格按用户提供的 JSON 格式输出，"
              "不输出任何多余内容。")
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        # 注意：模板含 JSON 大括号，不能 str.format（会把 {..} 当占位符炸
        # KeyError）——用 replace 只替换 {transcript}
        future = pool.submit(llm.invoke, [("system", system),
                                          ("user", _PROMPT.replace("{transcript}", transcript))])
        resp = future.result(timeout=CANDIDATE_TIMEOUT_S + 10)
        out = resp.content if hasattr(resp, "content") else str(resp)
        out = str(out or "")
    except Exception as e:
        logger.warning("候选生成 LLM 失败（静默跳过）: sid=%s %s", session_id, e)
        return {"skipped": "llm_error"}
    finally:
        pool.shutdown(wait=False)

    # 5) 解析 JSON（容错：剥代码块标记）
    parsed = None
    try:
        text = out.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:]
        parsed = json.loads(text)
    except Exception:
        pass
    if not isinstance(parsed, dict) or parsed.get("skip") is True:
        return {"skipped": "no_candidate"}
    title = str(parsed.get("title") or "").strip()[:200]
    summary = str(parsed.get("summary") or "").strip()
    if not title or len(summary) < 40:
        return {"skipped": "weak_candidate"}

    refs = parsed.get("source_refs") or []
    refs = [str(r)[:36] for r in refs if isinstance(r, str)][:5]
    cid = db.add_candidate_note(
        user_id, session_id, title, summary,
        source_refs=json.dumps(refs, ensure_ascii=False),
        suggest_planet=str(parsed.get("suggest_planet") or "收件箱")[:100])
    if cid:
        logger.info("候选笔记生成: sid=%s cid=%s title=%s", session_id, cid, title)
        return {"generated": cid, "title": title}
    return {"skipped": "db_error"}


def _guarded(session_id: str, user_id: int, msg_count: int, total_chars: int) -> None:
    """后台任务壳：异常吞掉并摘除 in-flight（绝不把异常抛给线程池）"""
    try:
        run_candidate_gen(session_id, user_id, msg_count, total_chars)
    except Exception:
        logger.exception("候选生成后台任务异常: sid=%s", session_id)
    finally:
        with _inflight_lock:
            _inflight.discard(session_id)
