"""Agent 私有层记忆存储（T30 P1-9，2026-12-01；方案 agent-relations-2026-11 §5.4）

三层记忆的第二层：每 agent 一个记忆目录（云端权威 + 本地缓存，已拍板 A）：
    data/.yuan/{user_id}/agent_memory/{agent_name}/
    ├─ MEMORY.md     # 索引（≤200 行；注入时只读索引）
    └─ {slug}.md     # 主题文件（≤2000 字；frontmatter 命中统计；按需读）

agent_name 枚举（身份与 agent_kind 对齐）：orchestrator（统筹）/ claude / automation。

注入口径（§5.4）：每个 agent 只注入「共享层 + 自己的私有层」；统筹额外可读
全部 agent 私有层索引（做委派决策），不读全文——防污染 + 可调度。
写入口：云端进程（网页记忆页端点 / 本地 Agent 的 get_agent_memory 工具经
/api/v1/agent/agent-memory 只读拉取缓存）。本地缓存目录
data/agent_memory_cache/{agent_name}/ 由工具维护，离线可读。

主题文件 frontmatter：
    ---
    created_at: 2026-12-01T10:00:00.000000
    updated_at: 2026-12-01T10:00:00.000000
    hit_count: 0
    last_hit: ""
    ---
    正文（≤2000 字）

索引 MEMORY.md 每行一条：`## {slug} — {摘要}`（摘要=正文首非空行去 ## 前缀截 60 字，
写入主题时自动维护）。并发：per-(user,agent) 锁 + 主题文件原子替换。
"""
import json
import os
import re
import threading
import uuid
from datetime import datetime
from typing import List, Optional

AGENTS = ("orchestrator", "claude", "automation")
AGENT_LABELS = {"orchestrator": "统筹", "claude": "Claude Code", "automation": "自动化"}
MEMORY_INDEX = "MEMORY.md"
MAX_INDEX_LINES = 200      # 索引行上限（方案 §5.4）
MAX_TOPIC_CHARS = 2000     # 主题正文上限（工具输出全链路截断纪律）
INJECT_MAX_CHARS = 3000    # 注入块总截断（索引只读注入，不整包塞上下文）

_SLUG_RE = re.compile(r"^[\w一-鿿-]{1,40}$")
_LOCKS: dict = {}
_LOCKS_GUARD = threading.Lock()
# 命中统计写回节流（进程内 60s，同 memory_store 口径）
_last_hit_write: dict = {}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S.%f")


def valid_agent(agent: str) -> bool:
    return agent in AGENTS


def valid_slug(slug: str) -> bool:
    """slug 白名单：中英数下划线连字符，禁路径分隔/..（防路径穿越）"""
    return bool(_SLUG_RE.match(str(slug or "")))


def _dir(user_id, agent: str) -> str:
    # 惰性导入：测试 monkeypatch utils.data_path.root_path 才能生效
    from utils.data_path import root_path
    return os.path.join(root_path(), "data", ".yuan", str(user_id), "agent_memory", agent)


def _lock(user_id, agent: str) -> threading.RLock:
    key = f"{user_id}:{agent}"
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _parse_frontmatter(raw: str) -> dict:
    """读主题文件 frontmatter（键值标量）"""
    meta = {}
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            block = raw[3:end]
            for ln in block.splitlines():
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    meta[k.strip()] = v.strip()
    return meta


def _topic_body(raw: str) -> str:
    end = raw.find("\n---", 3) if raw.startswith("---") else -1
    return raw[end + 4:].strip() if end != -1 else raw.strip()


def _summary_of(text: str) -> str:
    """索引摘要：正文首非空行去 ## 前缀，截 60 字"""
    for ln in (text or "").splitlines():
        ln = ln.strip().lstrip("#").strip()
        if ln:
            return ln[:60]
    return ""


def load_index(user_id, agent: str) -> List[str]:
    """读索引行数组（不含首行标题）；不存在返回 []"""
    if not valid_agent(agent):
        return []
    path = os.path.join(_dir(user_id, agent), MEMORY_INDEX)
    try:
        with open(path, encoding="utf-8") as f:
            lines = [ln.rstrip("\n") for ln in f if ln.strip()]
    except OSError:
        return []
    # 索引行以 "## " 开头；首行标题（"# "）跳过
    return [ln for ln in lines if ln.startswith("## ")]


def _read_topic_file(user_id, agent: str, slug: str) -> Optional[str]:
    path = os.path.join(_dir(user_id, agent), f"{slug}.md")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _write_topic_file(user_id, agent: str, slug: str, raw: str) -> None:
    d = _dir(user_id, agent)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, f".{slug}-{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(tmp, os.path.join(d, f"{slug}.md"))
    finally:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _write_index(user_id, agent: str, lines: List[str]) -> None:
    d = _dir(user_id, agent)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, f".index-{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(f"# {AGENT_LABELS.get(agent, agent)} 工作记忆索引\n")
            for ln in lines:
                f.write(ln + "\n")
        os.replace(tmp, os.path.join(d, MEMORY_INDEX))
    finally:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def list_topics(user_id, agent: str) -> List[dict]:
    """主题清单（含大小/命中统计——网页记忆页与注入共用口径）"""
    if not valid_agent(agent):
        return []
    d = _dir(user_id, agent)
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for name in names:
        if not name.endswith(".md") or name == MEMORY_INDEX:
            continue
        slug = name[:-3]
        if not valid_slug(slug):
            continue
        path = os.path.join(d, name)
        try:
            raw = open(path, encoding="utf-8").read()
        except OSError:
            continue
        meta = _parse_frontmatter(raw)
        body = _topic_body(raw)
        out.append({
            "slug": slug,
            "summary": _summary_of(body),
            "bytes": len(raw.encode("utf-8")),
            "chars": len(body),
            "lines": len(body.splitlines()),
            "hit_count": int(meta.get("hit_count") or 0),
            "last_hit": meta.get("last_hit", ""),
            "created_at": meta.get("created_at", ""),
            "updated_at": meta.get("updated_at", ""),
        })
    out.sort(key=lambda t: t["updated_at"] or t["created_at"] or "", reverse=True)
    return out


def read_topic(user_id, agent: str, slug: str, mark_hit: bool = False) -> Optional[dict]:
    """读主题正文。mark_hit=True（LLM 工具调用）：命中统计 +1（60s 节流）"""
    if not valid_agent(agent) or not valid_slug(slug):
        return None
    with _lock(user_id, agent):
        raw = _read_topic_file(user_id, agent, slug)
        if raw is None:
            return None
        if mark_hit:
            _mark_hit_locked(user_id, agent, slug, raw)
        return {"slug": slug, "text": _topic_body(raw)}


def write_topic(user_id, agent: str, slug: str, text: str) -> dict:
    """写/改主题（网页记忆页 PUT）：超 2000 字拒绝；自动维护索引行与摘要；
    索引行数超上限拒绝（提示用户先删再写）。返回 {"ok", "summary", "bytes"}"""
    if not valid_agent(agent):
        return {"ok": False, "detail": "未知智能体"}
    if not valid_slug(slug):
        return {"ok": False, "detail": "主题名不合法（1-40 字中英文数字连字符）"}
    body = (text or "").strip()
    if not body:
        return {"ok": False, "detail": "内容为空"}
    if len(body) > MAX_TOPIC_CHARS:
        return {"ok": False, "detail": f"超过 {MAX_TOPIC_CHARS} 字上限"}
    with _lock(user_id, agent):
        # 索引维护先校验后落盘（防「文件已写、索引被拒」中间态）：
        # 同 slug 行更新摘要，否则追加（先移除旧行防重复）
        summary = _summary_of(body)
        line = f"## {slug} — {summary}"
        lines = [ln for ln in load_index(user_id, agent) if not ln.startswith(f"## {slug} — ")]
        lines.append(line)
        if len(lines) > MAX_INDEX_LINES:
            return {"ok": False, "detail": f"索引超过 {MAX_INDEX_LINES} 行上限，请先删除旧主题"}
        old = _read_topic_file(user_id, agent, slug)
        meta = _parse_frontmatter(old) if old else {}
        now = _now()
        raw = (
            "---\n"
            f"created_at: {meta.get('created_at') or now}\n"
            f"updated_at: {now}\n"
            f"hit_count: {int(meta.get('hit_count') or 0)}\n"
            f"last_hit: {meta.get('last_hit', '')}\n"
            "---\n" + body + "\n"
        )
        _write_topic_file(user_id, agent, slug, raw)
        _write_index(user_id, agent, lines)
        return {"ok": True, "summary": summary, "bytes": len(raw.encode("utf-8"))}


def delete_topic(user_id, agent: str, slug: str) -> dict:
    """删主题（网页记忆页 DELETE）：删文件 + 索引行移除"""
    if not valid_agent(agent) or not valid_slug(slug):
        return {"ok": False, "detail": "参数不合法"}
    with _lock(user_id, agent):
        path = os.path.join(_dir(user_id, agent), f"{slug}.md")
        try:
            os.remove(path)
        except OSError:
            return {"ok": False, "detail": "主题不存在"}
        lines = [ln for ln in load_index(user_id, agent) if not ln.startswith(f"## {slug} — ")]
        _write_index(user_id, agent, lines)
        return {"ok": True}


def stats(user_id) -> List[dict]:
    """各 agent 概览（网页记忆页分组头）：主题数/总大小/最近更新"""
    out = []
    for agent in AGENTS:
        topics = list_topics(user_id, agent)
        out.append({
            "agent": agent,
            "label": AGENT_LABELS[agent],
            "topics": len(topics),
            "total_bytes": sum(t["bytes"] for t in topics),
            "hits": sum(t["hit_count"] for t in topics),
            "updated_at": max((t["updated_at"] or "" for t in topics), default=""),
        })
    return out


def inject_context(user_id, agent_name: str) -> str:
    """注入块（云端统筹 system prompt / 本地进程）：agent 注入自己私有层索引；
    统筹（orchestrator）额外注入其他 agent 索引（可读各索引做委派决策，不读全文）。
    全部索引合计截断 INJECT_MAX_CHARS——引用式注入，不整包塞上下文。"""
    if not valid_agent(agent_name):
        return ""
    targets = list(AGENTS) if agent_name == "orchestrator" else [agent_name]
    blocks = []
    total = 0
    for agent in targets:
        lines = load_index(user_id, agent)
        if not lines:
            continue
        block = f"【{AGENT_LABELS[agent]} 工作记忆索引】：\n" + "\n".join(lines)
        if total + len(block) > INJECT_MAX_CHARS:
            rest = INJECT_MAX_CHARS - total
            if rest > 60:
                block = block[:rest] + "\n…（索引过长已截断）"
            else:
                break
        blocks.append(block)
        total += len(block)
    return "\n\n".join(blocks)


def _mark_hit_locked(user_id, agent: str, slug: str, raw: str) -> None:
    """命中统计写回（60s 进程内节流）"""
    import time as _time
    key = f"{user_id}:{agent}"
    if _time.time() - _last_hit_write.get(key, 0) < 60:
        return
    meta = _parse_frontmatter(raw)
    now = _now()
    new_raw = (
        "---\n"
        f"created_at: {meta.get('created_at', '')}\n"
        f"updated_at: {meta.get('updated_at', '')}\n"
        f"hit_count: {int(meta.get('hit_count') or 0) + 1}\n"
        f"last_hit: {now}\n"
        "---\n" + _topic_body(raw) + "\n"
    )
    _last_hit_write[key] = _time.time()
    _write_topic_file(user_id, agent, slug, new_raw)


def export_all(user_id, agent: str) -> dict:
    """全量导出（本地 Agent 缓存拉取端点）：索引 + 主题正文打包"""
    if not valid_agent(agent):
        return {"index": [], "topics": []}
    return {
        "index": load_index(user_id, agent),
        "topics": [{"slug": t["slug"], "text": (read_topic(user_id, agent, t["slug"]) or {}).get("text", ""),
                    "summary": t["summary"]}
                   for t in list_topics(user_id, agent)],
    }


def clear(user_id) -> None:
    """清空该用户全部 agent 私有层（测试/注销用）"""
    import shutil
    from utils.data_path import root_path
    d = os.path.join(root_path(), "data", ".yuan", str(user_id), "agent_memory")
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
