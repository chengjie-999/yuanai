"""笔记 AI 字段生成链（知识星球 P2，2026-11-21；路线
docs/knowledge-planet-vision-2026-11.md §4「笔记 AI 字段」）

笔记创建/内容变化后 fire-and-forget：AI 自动填充摘要 + 标签（写回提案制的
「AI 字段自动填充」面——摘要/标签是派生展示层，不污染正文）。源变检测：
ai_fields_hash 锚定上次生成时的正文哈希，内容变了（hash 不同）才重新生成
（订阅笔记内容 hash 语义）。护栏同折叠：in-flight 防重 + 每日限额 + 异常全吞。
"""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=1)
_inflight: set = set()
_inflight_lock = threading.Lock()

_PROMPT = """阅读下面这篇笔记，自动填充两个展示字段（不修改正文）：

1. summary：一句话摘要（≤80 字，提炼主题与核心结论）
2. tags：2-5 个标签，逗号分隔（主题/方法/领域关键词，每个 ≤8 字）

只输出 JSON（不要代码块标记）：
{{"summary": "...", "tags": "标签1,标签2"}}

笔记：
{content}"""


def maybe_schedule_note_fields(user_id: int, nid: int) -> bool:
    """请求内入队（in-flight 防重 + 异常全吞）。返回是否已调度。"""
    try:
        from config.settings import NOTE_FIELDS_ENABLED
        if not NOTE_FIELDS_ENABLED or not user_id or not nid:
            return False
        key = f"{user_id}:{nid}"
        with _inflight_lock:
            if key in _inflight:
                return False
            _inflight.add(key)
        try:
            _executor.submit(_guarded, user_id, nid, key)
            return True
        except Exception as e:
            logger.warning("笔记 AI 字段任务提交失败: %s", e)
            with _inflight_lock:
                _inflight.discard(key)
            return False
    except Exception:
        return False


def run_note_fields(user_id: int, nid: int) -> dict:
    """工作线程执行体（同步，可测试）。返回 {"filled": True} 或
    {"skipped": reason}；LLM 异常静默跳过（笔记展示不受影响）。"""
    from config.settings import NOTE_FIELD_MODEL, NOTE_FIELDS_DAILY_MAX, NOTE_FIELDS_TIMEOUT_S
    from db.session import get_db
    from yuanai_core.pure.vault_note import note_body_hash

    db = get_db()
    note = db.get_note(nid, user_id)
    if not note:
        return {"skipped": "no_note"}
    content = str(note.get("content") or "").strip()
    if len(content) < 120:
        return {"skipped": "too_short"}
    content_hash = note_body_hash(content, note.get("map_id") or 0)
    if note.get("ai_fields_hash") == content_hash:
        return {"skipped": "unchanged"}  # 源变检测：内容没变不重烧 LLM

    if NOTE_FIELDS_DAILY_MAX > 0:
        try:
            from api.v1.db_helpers import check_daily_quota
            if not check_daily_quota(f"notef:{user_id}", NOTE_FIELDS_DAILY_MAX):
                return {"skipped": "daily_quota_exceeded"}
        except Exception:
            pass

    from yuanai_core.core.lc import get_llm
    llm = get_llm(NOTE_FIELD_MODEL, reasoning=False, temperature=0.3,
                  timeout=NOTE_FIELDS_TIMEOUT_S, usage_purpose="note_fields")
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        future = pool.submit(llm.invoke, [("system", "你是知识笔记助理。严格按 JSON 格式输出，不输出多余内容。"),
                                          ("user", _PROMPT.replace("{content}", content[:6000]))])
        resp = future.result(timeout=NOTE_FIELDS_TIMEOUT_S + 10)
        out = resp.content if hasattr(resp, "content") else str(resp)
        out = str(out or "")
    except Exception as e:
        logger.warning("笔记 AI 字段 LLM 失败（静默跳过）: nid=%s %s", nid, e)
        return {"skipped": "llm_error"}
    finally:
        pool.shutdown(wait=False)

    try:
        text = out.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:]
        parsed = json.loads(text)
    except Exception:
        return {"skipped": "bad_json"}
    if not isinstance(parsed, dict):
        return {"skipped": "bad_json"}
    summary = str(parsed.get("summary") or "").strip()
    tags = str(parsed.get("tags") or "").strip()
    if not summary and not tags:
        return {"skipped": "empty"}
    if db.set_note_ai_fields(nid, user_id, summary, tags, content_hash):
        return {"filled": True, "summary": summary[:30], "tags": tags[:30]}
    return {"skipped": "db_error"}


def _guarded(user_id: int, nid: int, key: str) -> None:
    """后台任务壳：异常吞掉并摘除 in-flight"""
    try:
        run_note_fields(user_id, nid)
    except Exception:
        logger.exception("笔记 AI 字段后台任务异常: nid=%s", nid)
    finally:
        with _inflight_lock:
            _inflight.discard(key)
