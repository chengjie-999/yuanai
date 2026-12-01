TOOL_CATEGORY = "memory"

"""Agent 私有层记忆工具（T30 P1-9，2026-12-01）— 双路径 + 本地缓存：

- 云端进程：直读 data/.yuan/{uid}/agent_memory/ 存储（唯一真相）
- 本地 Agent（远程云端）：经 /api/v1/agent/agent-memory HTTP 全量同步到
  本地缓存 data/agent_memory_cache/{agent}/（1h 节流；同步失败读旧缓存
  兜底——「云端权威 + 本地缓存」已拍板 A，离线可读）

注入口径（方案 §5.4）：每个 agent 读「自己的私有层」；统筹额外可读其他
agent 索引做委派决策（agent_name 显式指定），不读全文。
删除类操作不暴露为 LLM 工具（user_memory 安全事故教训同款）——
管理入口只有网页记忆页。
"""
import json
import os
import time as _time
import uuid

from langchain_core.tools import tool
from yuanai_core.rag import current_user_id
from yuanai_core.tools._agent_remote import is_remote_agent, agent_http as _agent_http

CACHE_TTL_S = 3600  # 本地缓存同步节流（1h）
AGENTS = ("orchestrator", "claude", "automation")
AGENT_LABELS = {"orchestrator": "统筹", "claude": "Claude Code", "automation": "自动化"}


def _cache_dir(agent: str) -> str:
    from utils.data_path import root_path
    return os.path.join(root_path(), "data", "agent_memory_cache", agent)


def _read_cache(agent: str) -> dict:
    """读本地缓存 {synced_at, index:[], topics:{slug: text}}；无缓存返回空"""
    d = _cache_dir(agent)
    out = {"synced_at": "", "index": [], "topics": {}}
    ip = os.path.join(d, "index.json")
    try:
        with open(ip, encoding="utf-8") as f:
            meta = json.load(f)
        out["synced_at"] = meta.get("synced_at", "")
        out["index"] = list(meta.get("index", []))
    except (OSError, ValueError):
        return out
    try:
        for name in os.listdir(d):
            if not name.endswith(".md"):
                continue
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    out["topics"][name[:-3]] = f.read()
            except OSError:
                continue
    except OSError:
        pass
    return out


def _write_cache(agent: str, data: dict) -> None:
    """全量写本地缓存（原子替换）：index.json + 主题 .md"""
    d = _cache_dir(agent)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, f".index-{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"synced_at": data.get("synced_at", ""),
                       "index": list(data.get("index", []))}, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(d, "index.json"))
    finally:
        if os.path.isfile(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    for slug, text in (data.get("topics") or {}).items():
        if not slug or not text:
            continue
        tp = os.path.join(d, f".{slug}-{uuid.uuid4().hex[:8]}.tmp")
        try:
            with open(tp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tp, os.path.join(d, f"{slug}.md"))
        except OSError:
            pass
        finally:
            if os.path.isfile(tp):
                try:
                    os.remove(tp)
                except OSError:
                    pass


def _sync_cache(uid: int, agent: str) -> dict:
    """HTTP 全量同步云端权威 → 本地缓存；失败返回 None（调用方回退旧缓存）"""
    try:
        r = _agent_http(f"/agent-memory?agent={agent}&user_id={uid}", "GET")
    except Exception:
        return None
    if not r.get("ok"):
        return None
    from yuanai_core.pure.beijing_time import beijing_now
    data = {
        "synced_at": beijing_now().strftime("%Y-%m-%d %H:%M:%S"),
        "index": list(r.get("index", [])),
        "topics": {t.get("slug"): t.get("text", "")
                   for t in (r.get("topics") or []) if t.get("slug")},
    }
    _write_cache(agent, data)
    return data


def _get_remote(agent: str) -> dict:
    """本地 Agent 路径：缓存新鲜直接读；过期/缺失先同步（失败回退旧缓存）"""
    uid = current_user_id.get()
    cache = _read_cache(agent)
    fresh = False
    try:
        ip = os.path.join(_cache_dir(agent), "index.json")
        if os.path.isfile(ip) and _time.time() - os.path.getmtime(ip) < CACHE_TTL_S:
            fresh = True
    except OSError:
        fresh = False
    if not fresh:
        synced = _sync_cache(uid, agent)
        if synced:
            cache = synced
        elif not cache.get("index") and not cache.get("topics"):
            return {"synced_at": "", "index": [], "topics": {},
                    "error": "云端同步失败且本地无缓存（Agent 离线且未同步过）"}
    return cache


@tool
def get_agent_memory(agent_name: str = "", topic: str = "") -> str:
    """读取指定智能体的工作记忆（分层记忆私有层，云端权威）。
agent_name: orchestrator（统筹，缺省）/claude/automation——统筹可读各
智能体索引做委派决策；topic: 主题名（见索引行「## 主题名 — 摘要」）给
定时返回该主题正文，缺省返回记忆索引。"""
    from yuanai_core.agent_memory import valid_agent
    agent = (agent_name or "orchestrator").strip()
    if not valid_agent(agent):
        return f"未知智能体 {agent_name or ''}（可选 orchestrator/claude/automation）"
    uid = current_user_id.get()
    label = AGENT_LABELS.get(agent, agent)

    sync_note = ""
    topics = {}
    if is_remote_agent():
        data = _get_remote(agent)
        if data.get("error"):
            return f"读取{label}工作记忆失败：{data['error']}"
        topics = data.get("topics") or {}
        lines = data.get("index") or []
        sync_note = f"（本地缓存，同步于 {data.get('synced_at') or '未知'}）"
    else:
        from yuanai_core import agent_memory
        lines = agent_memory.load_index(uid, agent)

    if not lines:
        return f"{label}暂无工作记忆（可在网页「记忆」页添加主题）"

    topic = (topic or "").strip()
    if topic:
        if is_remote_agent():
            text = topics.get(topic, "")
        else:
            from yuanai_core.agent_memory import read_topic
            t = read_topic(uid, agent, topic, mark_hit=True)  # V1-9 命中统计
            text = (t or {}).get("text", "")
        if not text:
            return f"{label}的记忆索引里没有主题「{topic}」（索引如下）：\n" + "\n".join(lines)
        return f"【{label}工作记忆 · {topic}】\n{text}{sync_note}"

    return f"【{label}工作记忆索引】\n" + "\n".join(lines) + \
        f"\n（需要细节时用 get_agent_memory(agent_name=\"{agent}\", topic=\"主题名\") 读取）{sync_note}"
