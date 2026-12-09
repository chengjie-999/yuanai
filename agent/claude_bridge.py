"""Claude Code 桥接进程：以独立 agent_id 连接云端 WS Hub，让云端聊天直接对话本机 Claude Code

与 agent/main.py（统筹 Agent）不同：本进程不跑统筹 LLM，而是把每个 chat_request
交给 headless Claude Code（stream-json 双向流），把输出流式映射回 WS 事件：
sender(agent) → token/reasoning → tool_start/tool_end → done

用法:
    python -m agent.claude_bridge --server-url wss://cjyuanai.cn \\
        --agent-id <claude专用账号user_id> --agent-token <长令牌>

依赖:
- 本机安装并登录 Claude Code CLI（claude）
- 云端 CLAUDE_BRIDGE_AGENT_ID 配置为本进程的 agent_id

说明（2026-08）:
- 会话持久化: data/claude_sessions.json（cloud session_id → claude session uuid）
- 审批流（review 级命令确认）依赖 claude-agent-sdk 的 can_use_tool；
  当前网络无法安装 SDK（pypi.org 不通、清华源无包），审批暂未启用，
  review 级命令由提示词黑名单约束（同 Phase 1 delegate）
"""

import argparse
import asyncio
import codecs
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.ws_client import AgentWSClient
from yuanai_core.core.schemas import (
    ChatRequest, AgentEvent,
    token as ev_token, reasoning as ev_reasoning, tool_start as ev_tool_start,
    tool_end as ev_tool_end, done as ev_done, error_event, progress, sender_event,
    approval_event, todo_event, question_event, cwd_event,
)
# T36 C2（2026-12-04）：斜杠命令展开 / TodoWrite 清单映射 / 【提问】标记提取
# ——纯逻辑在 agent/bridge_interaction.py（dsh 桥接复用），此处只做事件发射接线
from agent.bridge_interaction import (expand_slash_command, is_clear_command,
                                      parse_todo_write, extract_questions)
from utils.data_path import root_path
from agent.bridge_policy import (build_allowed_tools, guard_ready,
                                 register_spawned_proc, unregister_spawned_proc, kill_spawned_tree)
# 共享桥接系统提示（2026-10-23 上移至 claude_loop——终端 CLI 与云端桥接同一份约束）
from agent.claude_loop import bridge_system_prompt as _bridge_system_prompt

logger = logging.getLogger("claude_bridge")

PROJECT_ROOT = root_path()
# 冻结版仓库目录解析（2026-10-19 初版 + 2026-11-08 傻瓜化 + 2026-11 可配置）：
# exe 内 root_path() 指向数据目录而非真实仓库 → guard_ready 永远 fail-closed。
# 选择链见 agent/cc_workspace.resolve_project_dir：CC_PROJECT_DIR（进程级覆盖）>
# 数据根 cc_config.json（持久化，set_project_dir 写入，无需改系统环境变量）>
# 源码根 / 内建 workspace（guard 三件套开箱就绪）——用户零配置，门禁不削弱。
from agent.cc_workspace import resolve_project_dir


def _project_root() -> str:
    """每次 spawn 重新解析：运行期切换工作目录后，下一轮即生效（不必重启）"""
    return resolve_project_dir()


def _cwd_for(req) -> str:
    """T56 C4（2026-12-09）：按请求所属项目解析工作目录——云端已按注册表
    解析好 project_name，机器侧 ensure_project 幂等就绪（机器侧再校验一次
    项目名，云边双守）；无项目 / 初始化失败一律回落全局目录，绝不阻断对话。"""
    name = getattr(req, "project_name", "") or ""
    if name:
        from agent.cc_workspace import ensure_project
        r = ensure_project(name)
        if r.get("ok") and r.get("path"):
            return r["path"]
        logger.warning("项目目录初始化失败，回落全局目录: %s", r.get("detail"))
    return _project_root()


def _cwd_snapshot(req=None) -> dict:
    """T37 C1（2026-12-04）：当前工作目录快照（cwd + 是否 git 仓库 + 分支）。
    T56：带请求时按请求所属项目解析（CC 窗口项目切换下一条消息即生效）。
    git 探测容错：无 .git / git 不可用一律按非仓库处理，绝不拖垮对话流。"""
    cwd = _cwd_for(req) if req is not None else _project_root()
    is_git = os.path.isdir(os.path.join(cwd, ".git"))
    branch = ""
    if is_git:
        try:
            out = subprocess.run(
                ["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True, timeout=5, creationflags=_NO_WINDOW,
            )
            if out.returncode == 0:
                branch = out.stdout.decode("utf-8", errors="replace").strip()
        except Exception:
            branch = ""
    return {"cwd": cwd, "is_git": is_git, "branch": branch}


PROJECT_ROOT = resolve_project_dir()
SESSIONS_FILE = os.path.join(PROJECT_ROOT, "data", "claude_sessions.json")
HEARTBEAT_SECONDS = 30
MAX_TOOL_OUTPUT = 2000
CLAUDE_CLI = "claude"
BRIDGE_TIMEOUT = 900  # 单次会话最长 15 分钟

_DISALLOWED_TOOLS = "WebFetch,WebSearch"
# 会话锁看门狗（P0 自愈）：上一请求占用锁超过该秒数（子进程卡死等）→ 新请求
# 到来时强制杀子进程 + 复位锁 + 人话报错；CLAUDE_BRIDGE_LOCK_TIMEOUT 可配
LOCK_TIMEOUT = int(os.getenv("CLAUDE_BRIDGE_LOCK_TIMEOUT", "600"))
# 委派静默化（P0）：Windows 下不弹空控制台窗口（0x08000000）；非 Windows 无此概念
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
_STDERR_TAIL = 2000  # 失败时带回 stderr 末尾字数（失败不再无日志）


class SessionStore:
    """cloud session_id → claude session uuid 映射（单进程写，temp+rename）"""

    def __init__(self, path: str):
        self._path = path
        self._data = {}

    def load(self):
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        except Exception:
            self._data = {}

    def get(self, cloud_sid: str):
        if not cloud_sid:
            return None
        entry = self._data.get(cloud_sid)
        return entry.get("claude_session_id") if entry else None

    def put(self, cloud_sid: str, claude_sid: str, project: Optional[dict] = None):
        if not cloud_sid or not claude_sid:
            return
        now = time.time()
        entry = {"claude_session_id": claude_sid, "created": now, "updated": now}
        # T56 C4（2026-12-09）：会话↔项目映射落档（供本地会话回传/调试；
        # 云端 DB 注册表仍是唯一权威，此处只是镜像）
        if project and (project.get("project_id") or project.get("project_name")):
            entry["project_id"] = project.get("project_id")
            entry["project_name"] = project.get("project_name")
        self._data[cloud_sid] = entry
        # 清理：>30 天未更新或超过 200 条
        self._data = {
            k: v for k, v in self._data.items()
            if now - float(v.get("updated", now)) < 30 * 86400
        }
        if len(self._data) > 200:
            for k in sorted(self._data, key=lambda k: self._data[k].get("updated", 0))[:len(self._data) - 200]:
                del self._data[k]
        self._save()

    def clear(self, cloud_sid: str):
        if cloud_sid in self._data:
            del self._data[cloud_sid]
            self._save()

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self._path), exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self._path)
        except Exception as e:
            logger.warning("会话映射保存失败: %s", e)


def _urlreq_request_json(base: str, agent_id: str, secret: str, body: dict):
    """带 Agent 鉴权头的 POST（返回 None 表示失败）。T23-P2：urllib 收口
    agent_remote.agent_http_call 单点。"""
    from yuanai_core.pure.agent_remote import agent_http_call
    r = agent_http_call(base, "/api/v1/agent/bridge-memory", "POST",
                        body, agent_id, secret, timeout=10)
    return None if r.get("ok") is False else r


def _extract_prompt(req: ChatRequest) -> str:
    """取最后一条 user 消息文本（兼容 content 为 str 或文本块列表）"""
    for m in reversed(req.messages):
        if isinstance(m, dict) and m.get("role") == "user":
            content = m.get("content", "")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
                return "\n".join(parts)
    return ""


def _tool_result_content(result_block: dict) -> str:
    """提取 tool_result 文本（content 可能是 str 或 block 列表）"""
    content = result_block.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            c.get("text", "") for c in content
            if isinstance(c, dict) and c.get("type") == "text"
        )
    return str(content)


class ClaudeBridgeHandler:
    """把 chat_request 交给 headless Claude Code 并流式映射为 WS 事件"""

    def __init__(self, ws_send=None, server_url: str = "", agent_id: str = "",
                 agent_token: str = "", sdk_mode: bool | None = None):
        self._ws_send = ws_send  # callable(event) fire-and-forget（心跳等旁路事件）
        self._server_url = server_url  # 记忆上传用（【记住】标记 → 云端 REST）
        # 2026-10-19 修复：agent_id/token 此前未保存（getattr 永远为空）——
        # 二合一进程又没传 server_url，【记住】记忆写入实际永远 no-op
        self._agent_id = agent_id
        self._agent_token = agent_token
        self._sessions = SessionStore(SESSIONS_FILE)
        self._sessions.load()
        self._locks = {}  # cloud session_id -> asyncio.Lock（防并发 query）
        # 会话锁看门狗状态（P0 自愈）：锁获取时刻 / 活动子进程+任务 / rid→锁映射
        self._lock_since = {}   # lock_key -> monotonic 秒（锁被占用时有效）
        self._active = {}       # lock_key -> {"proc": Process|None, "task": Task|None}
        self._rid_key = {}      # request_id -> lock_key（stop_request 反查）
        self._pending_approvals = {}  # decision_id -> asyncio.Future（SDK 审批流）
        self._sdk_mode = sdk_mode  # None=auto（有凭证即 SDK，否则 CLI）；True/False 强制
        # 全局并发上限：Claude Code 子进程重量级（内存 + 网关配额），默认 2
        max_conc = int(os.getenv("CLAUDE_BRIDGE_MAX_CONCURRENCY", "2"))
        self._sem = asyncio.Semaphore(max_conc)

    async def stream(self, req: ChatRequest) -> "asyncio.AsyncGenerator[AgentEvent, None]":
        rid = req.request_id

        # T37 C1（2026-12-04）：每轮会话开始上报当前工作目录（cwd 条数据源；
        # 切换目录后下一条消息即带新值——前端无需额外刷新通道）。
        # T56：带请求按请求所属项目解析（CC 窗口切项目下一条消息即生效）
        snap = _cwd_snapshot(req)
        yield cwd_event(snap["cwd"], rid, is_git=snap["is_git"],
                        branch=snap["branch"], sender="claude")

        # 审批决议：只对 SDK 模式有意义（CLI 模式无审批流）
        if req.decision:
            decision_id = req.decision.get("decision_id", "")
            fut = self._pending_approvals.pop(decision_id, None)
            logger.info("审批决议到达: %s approve=%s pending=%s → %s",
                        decision_id[:8], bool(req.decision.get("approve")),
                        list(self._pending_approvals.keys())[:5],
                        "配对成功" if fut else "无挂起审批")
            if fut and not fut.done():
                fut.set_result(bool(req.decision.get("approve")))
            yield ev_done("", "", rid)
            return

        prompt = _extract_prompt(req)
        if not prompt:
            yield ev_done("", "", rid)
            return

        # T36 C2（2026-12-04）：斜杠命令桥接层展开（headless 模式不解析斜杠）
        # + /clear 新会话。在锁/子进程之前处理——坏命令不占会话锁不烧模型
        if is_clear_command(prompt):
            self._sessions.clear(req.session_id)
            yield ev_done("已开启新会话：与本机的上下文已清空，接下来是新话题。", "", rid)
            return
        expanded, expand_err = expand_slash_command(prompt, _cwd_for(req))
        if expand_err:
            yield error_event(expand_err, rid)
            return
        if expanded is not None:
            prompt = expanded

        lock_key = req.session_id or "global"
        lock = self._locks.setdefault(lock_key, asyncio.Lock())
        if lock.locked():
            since = self._lock_since.get(lock_key)
            elapsed = int(time.monotonic() - since) if since else 0
            if since is not None and time.monotonic() - since >= LOCK_TIMEOUT:
                # P0 会话锁看门狗：上一请求卡死（子进程挂死/无产出）→ 强杀 + 复位锁
                logger.warning("会话锁看门狗触发：%s 占用 %ds 未释放，强制终止并复位",
                               lock_key[:12], elapsed)
                self._reset_lock(lock_key)
                yield error_event("上一任务卡死已终止，请重试", rid)
                return
            # P3-2 委派失败人话：可行动指引（稍候重发 / 看门狗自动复位）
            yield error_event(f"Claude Code 正在处理上一请求（已运行 {elapsed}s），"
                              f"请稍候片刻后重发；超过 {LOCK_TIMEOUT // 60} 分钟无响应会自动终止并复位，"
                              "届时直接重试即可", rid)
            return
        if self._sem.locked():
            yield error_event("本机 Claude Code 正忙（并发任务已满），请稍后再试", rid)
            return
        # 登记锁占用（看门狗依据）：任务=当前消费任务（SDK 取消用）、proc=CLI 子进程
        since = time.monotonic()
        self._lock_since[lock_key] = since
        active = {"proc": None, "task": asyncio.current_task()}
        self._active[lock_key] = active
        self._rid_key[rid] = lock_key
        try:
            async with self._sem:
                async with lock:
                    # SDK 决策：auto 模式按凭证有无（有 → SDK 全功能，无 → CLI 兜底）
                    # C9（2026-10-29）：凭证之外还须端点合规（ANTHROPIC_BASE_URL 显式
                    # 指向境内网关）；未设置/官方端点 → 不启用 SDK，降级 CLI
                    from agent.claude_loop import load_credentials, endpoint_compliant
                    use_sdk = self._sdk_mode
                    if use_sdk is None:
                        use_sdk = bool(load_credentials()) and endpoint_compliant()
                    elif use_sdk and not endpoint_compliant():
                        logger.warning("C9 出境开关：--sdk 强制但端点未指向合规网关"
                                       "（ANTHROPIC_BASE_URL 未设置或为官方端点），降级 CLI")
                        use_sdk = False
                    if use_sdk:
                        async for ev in self._run_sdk_query(req, rid):
                            yield ev
                    else:
                        async for ev in self._run_query(req, rid, prompt, lock_key):
                            yield ev
        finally:
            # 身份守卫：只有仍指向本请求才清理——看门狗复位后新请求可能已占用该 key
            if self._active.get(lock_key) is active:
                self._active.pop(lock_key, None)
            if self._rid_key.get(rid) == lock_key:
                self._rid_key.pop(rid, None)
            if self._lock_since.get(lock_key) == since:
                self._lock_since.pop(lock_key, None)

    def _reset_lock(self, lock_key: str):
        """看门狗/停止联动共用的强制复位：杀 CLI 子进程 + 取消 SDK 活动任务 +
        移除锁对象。旧持有者最终退出时解锁的是已废弃的锁对象，无副作用"""
        active = self._active.pop(lock_key, None)
        if active:
            proc = active.get("proc")
            if proc is not None and proc.returncode is None:
                try:
                    proc.kill()
                except Exception as e:
                    logger.warning("杀子进程失败: %s", e)
            task = active.get("task")
            if task is not None and not task.done():
                task.cancel()
        self._lock_since.pop(lock_key, None)
        self._locks.pop(lock_key, None)

    def stop(self, rid: str):
        """stop_request 联动（云端「停止生成」→ 本机）：终止 rid 对应的活动
        子进程/任务；锁随旧持有者退出自然释放，无需额外复位"""
        lock_key = self._rid_key.get(rid)
        if not lock_key:
            logger.info("停止请求无对应活动任务: %s", rid[:8] if rid else "(空)")
            return
        logger.info("收到停止生成：终止挂起委派 rid=%s", rid[:8])
        self._reset_lock(lock_key)
        self._rid_key.pop(rid, None)  # 本请求已终止，映射立即失效

    async def _wait_decision_future(self, decision_id: str, tool_name: str, command: str, rid: str):
        """主事件循环内：注册审批 Future → 发 approval 事件 → 等云端 decision 回传。
        超时返回 None（调用方 fail-closed 默认 deny）"""
        from agent.claude_loop import APPROVAL_TIMEOUT
        fut = asyncio.get_running_loop().create_future()
        self._pending_approvals[decision_id] = fut
        logger.info("审批挂起: %s %s（等待云端决议，超时 %ss）",
                    decision_id[:8], tool_name, APPROVAL_TIMEOUT)
        if self._ws_send:
            self._ws_send(approval_event(decision_id, tool_name, command,
                                         cwd=str(PROJECT_ROOT), request_id=rid))
        try:
            result = await asyncio.wait_for(fut, timeout=APPROVAL_TIMEOUT)
            # 2026-12-04 live 验证修复：fut 的决议值是 bool（stream() 侧
            # set_result(bool(approve))），而 SDK loop 的 _wait_decision 只认
            # 字符串 "approve"/"deny"（bool 落入 else None → 全部误判超时 deny，
            # 同意也变成拒绝且审计标签错记「超时」）——此处源头映射回字符串。
            return "approve" if result else "deny"
        except asyncio.TimeoutError:
            logger.warning("审批超时（%ss），默认 deny: %s %s", APPROVAL_TIMEOUT,
                           tool_name, command[:80])
            return None
        finally:
            self._pending_approvals.pop(decision_id, None)

    async def _run_sdk_query(self, req: ChatRequest, rid: str):
        """SDK 直连模式：anthropic loop（P0 审批流自建）。凭证缺失/调用失败
        时降级回 CLI 子进程路径，保证桥接可用性。"""
        from agent.claude_loop import run_sdk_loop, load_credentials

        api_key = load_credentials()
        if not api_key:
            logger.warning("SDK 模式无可用凭证（env ANTHROPIC_API_KEY/AUTH_TOKEN 或 "
                           "~/.claude/.credentials.json），降级 CLI 模式")
            async for ev in self._run_query(req, rid, _extract_prompt(req)):
                yield ev
            return

        yield sender_event("claude", rid)

        # 审批回调（在 SDK loop 的工作线程执行）：经 run_coroutine_threadsafe
        # 把裁决请求投递到主事件循环（decision 由 stream() 在主循环 set_result）
        main_loop = asyncio.get_running_loop()

        def _on_approval(decision_id: str, tool_name: str, command: str):
            fut = asyncio.run_coroutine_threadsafe(
                self._wait_decision_future(decision_id, tool_name, command, rid),
                main_loop)
            return fut.result()  # "approve"/"deny"/None

        # 构建 SDK 消息历史（req.messages 已含云端全量历史；跳过 system 项）
        messages = []
        for m in req.messages:
            if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
                continue
            content = m.get("content", "")
            if isinstance(content, list):
                parts = [c.get("text", "") for c in content
                         if isinstance(c, dict) and c.get("type") == "text"]
                content = "\n".join(parts)
            if isinstance(content, str) and content.strip():
                messages.append({"role": m["role"], "content": content})

        is_error = False
        final_result = ""
        async for ev in run_sdk_loop(
                messages, api_key=api_key, system=_bridge_system_prompt(),
                on_approval=_on_approval):
            kind = ev.get("type", "")
            if kind == "token":
                yield ev_token(ev["data"], rid)
            elif kind == "reasoning":
                yield ev_reasoning(ev["data"], rid)
            elif kind == "tool_start":
                yield ev_tool_start(ev["data"]["name"], rid, sender="claude", args=ev["data"].get("args"))
                # T36 C2：TodoWrite → 任务清单事件（前端整组替换渲染）
                _todos = parse_todo_write(ev["data"].get("name", ""),
                                          ev["data"].get("args") or {})
                if _todos:
                    yield todo_event(_todos, rid, sender="claude")
            elif kind == "tool_end":
                yield ev_tool_end(ev["data"]["name"], ev["data"]["output"], rid, sender="claude",
                                  args=ev["data"].get("args"))
            elif kind == "approval":
                pass  # 审批事件已由 _on_approval 经 WS 直发（避免双重发送）
            elif kind == "done":
                final_result = ev["data"].get("display_content", "")
            elif kind == "error":
                is_error = True
                final_result = ev["data"]

        # SDK 直连失败且无产出 → 降级 CLI 路径兜底
        if is_error and not final_result:
            logger.warning("SDK loop 无产出，降级 CLI 模式")
            async for ev in self._run_query(req, rid, _extract_prompt(req)):
                yield ev
            return

        if is_error:
            yield error_event(f"Claude Code 执行失败: {final_result[:500]}", rid)
        else:
            # T36 C2：done 前发【提问】事件（前端问题卡；原文保留供 resume 续聊）
            for _q in extract_questions(final_result):
                yield question_event(_q, rid, sender="claude")
            self._flush_memory_markers(req, final_result)
            yield ev_done(final_result, "", rid)

    async def _run_query(self, req: ChatRequest, rid: str, prompt: str, lock_key: str = ""):
        claude_path = shutil.which(CLAUDE_CLI)
        if claude_path is None:
            yield error_event("本机未安装 Claude Code CLI（请先安装并登录 claude）", rid)
            return

        # fail-closed 门禁：安全钩子未就绪绝不 spawn 子进程（S0.1 C1 修复）
        # T56：按请求所属项目解析 cwd（项目文件夹 ensure_project 已落地
        # guard 三件套，门禁同口径）
        root = _cwd_for(req)
        ok, reason = guard_ready(root)
        if not ok:
            logger.error("拒绝启动 Claude Code：%s", reason)
            yield error_event(f"安全钩子未就绪，已拒绝启动 Claude Code：{reason}", rid)
            return

        yield sender_event("claude", rid)

        resume_sid = self._sessions.get(req.session_id)
        claude_sid = resume_sid or str(uuid.uuid4())
        cmd = [
            claude_path, "-p", prompt,
            "--output-format", "stream-json", "--verbose",
            "--include-partial-messages",
            "--permission-mode", "acceptEdits",
            "--allowedTools", build_allowed_tools(),
            "--disallowedTools", _DISALLOWED_TOOLS,
            "--setting-sources", "project",
            "--max-budget-usd", "10",
            "--append-system-prompt", _bridge_system_prompt(),
        ]
        # 已有会话用 --resume 续接；新会话用 --session-id 固定 UUID（--session-id 只用于新建）
        if resume_sid:
            cmd += ["--resume", resume_sid]
        else:
            cmd += ["--session-id", claude_sid]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=root,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=_NO_WINDOW,  # 委派静默化：不再每次弹空终端窗口
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "CLAUDE_CODE_BRIDGE": "1"},
        )
        # 登记子进程供会话锁看门狗/停止联动强杀（SDK 模式无子进程，取消任务即可）
        if lock_key:
            active = self._active.get(lock_key)
            if active is not None:
                active["proc"] = proc
        # P0 退出清子进程：登记 PID，托盘退出时 tree-kill 残留 claude
        register_spawned_proc(proc)

        tool_id_map = {}   # tool_use id -> tool name
        saw_delta = False  # 是否已收到流式 text_delta（用于 assistant 消息降级补发）
        final_result = ""
        final_session_id = claude_sid
        is_error = False
        result_obj = None  # 收到的 result 消息（未收到 = 进程异常退出）

        stderr_buf = ""  # 滚动保留 stderr 尾部——失败时带回返回（不再静默丢弃）

        async def _drain_stderr():
            # 2026-10-19 修复：stderr=PIPE 从不排水——管道写满后子进程阻塞、
            # 与等待 stdout EOF 互相死锁；并发排空并滚动保留末 _STDERR_TAIL 字
            nonlocal stderr_buf
            assert proc.stderr is not None
            try:
                async for chunk in proc.stderr:
                    stderr_buf += chunk.decode("utf-8", errors="replace")
                    if len(stderr_buf) > _STDERR_TAIL * 2:
                        stderr_buf = stderr_buf[-_STDERR_TAIL:]
            except Exception:
                pass

        async def _heartbeat():
            elapsed = 0
            while proc.returncode is None:
                await asyncio.sleep(HEARTBEAT_SECONDS)
                if proc.returncode is None:
                    elapsed += HEARTBEAT_SECONDS
                    # 总超时（BRIDGE_TIMEOUT 此前定义未用——子进程可能永久挂住占死并发槽）
                    if elapsed >= BRIDGE_TIMEOUT:
                        proc.kill()
                        break
                    if self._ws_send:
                        self._ws_send(progress(0, 0, f"Claude Code 思考中（{elapsed}s）...", rid))

        err_task = asyncio.create_task(_drain_stderr())
        hb_task = asyncio.create_task(_heartbeat())
        try:
            assert proc.stdout is not None

            # 2026-12-09 修复：stdout 按字节块到达，块边界会切断多字节 UTF-8
            # 字符——直接 errors="replace" 解码会在中文处插 � 乱码（用户报
            # 「CC 窗口对话乱码」）。增量解码器跨块续解 + 按行缓冲。
            async def _iter_lines():
                _dec = codecs.getincrementaldecoder("utf-8")(errors="replace")
                _buf = ""
                async for _raw in proc.stdout:
                    _buf += _dec.decode(_raw)
                    while "\n" in _buf:
                        _line, _buf = _buf.split("\n", 1)
                        yield _line
                if _buf:
                    yield _buf

            async for line in _iter_lines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                msg_type = obj.get("type", "")

                if msg_type == "stream_event":
                    ev = obj.get("event", {})
                    if ev.get("type") == "content_block_delta":
                        delta = ev.get("delta", {})
                        if delta.get("type") == "text_delta" and delta.get("text"):
                            saw_delta = True
                            yield ev_token(delta["text"], rid)
                        elif delta.get("type") == "thinking_delta" and delta.get("thinking"):
                            yield ev_reasoning(delta["thinking"], rid)

                elif msg_type == "assistant":
                    message = obj.get("message", {})
                    if message.get("parent_tool_use_id"):
                        continue  # 子 Agent 内部消息，不转发
                    blocks = message.get("content", [])
                    for b in blocks:
                        if b.get("type") == "tool_use":
                            name = b.get("name", "unknown")
                            tool_id_map[b.get("id", "")] = name
                            yield ev_tool_start(name, rid, sender="claude", args=b.get("input"))
                            # T36 C2：TodoWrite → 任务清单事件（CLI 与 SDK 同构）
                            _todos = parse_todo_write(name, b.get("input") or {})
                            if _todos:
                                yield todo_event(_todos, rid, sender="claude")
                        elif b.get("type") == "text" and not saw_delta:
                            # 无流式增量时降级补发完整文本
                            if b.get("text"):
                                yield ev_token(b["text"], rid)

                elif msg_type == "user":
                    message = obj.get("message", {})
                    if message.get("parent_tool_use_id"):
                        continue
                    for b in message.get("content", []):
                        if b.get("type") == "tool_result":
                            name = tool_id_map.get(b.get("tool_use_id", ""), "unknown")
                            output = _tool_result_content(b)
                            if b.get("is_error"):
                                output = f"[执行出错] {output}"
                            if len(output) > MAX_TOOL_OUTPUT:
                                output = output[:MAX_TOOL_OUTPUT] + "\n...(输出过长已截断)"
                            yield ev_tool_end(name, output, rid, sender="claude")

                elif msg_type == "result":
                    result_obj = obj
                    final_session_id = obj.get("session_id", claude_sid)
                    is_error = bool(obj.get("is_error"))
                    if not is_error:
                        final_result = obj.get("result", "")
                    else:
                        final_result = obj.get("result") or obj.get("subtype", "error")
        finally:
            hb_task.cancel()
            err_task.cancel()
            unregister_spawned_proc(proc)  # 子进程已结束/被杀，移出退出清杀清单

        # 未收到 result 消息 = 进程异常退出
        if result_obj is None:
            stderr_tail = stderr_buf[-_STDERR_TAIL:].strip()
            try:
                if proc.returncode is None:
                    await asyncio.wait_for(proc.wait(), 10)
                if proc.stderr:
                    # 排水任务取消后管道残留再读一次（合并尾部）
                    rest = (await proc.stderr.read()).decode("utf-8", errors="replace")
                    stderr_tail = (stderr_tail + rest)[-_STDERR_TAIL:]
            except Exception:
                pass
            is_error = True
            final_result = (f"Claude Code 进程异常退出（code={proc.returncode}）: {stderr_tail}"
                            "——可稍后重试；若持续失败请检查本机 claude 安装或工作目录配置")

        # 会话持久化
        if is_error or "error" in str((result_obj or {}).get("subtype", "")).lower():
            self._sessions.clear(req.session_id)
        else:
            # T56 C4：会话落档带上项目信息（本机镜像，云端注册表仍是权威）
            self._sessions.put(req.session_id, final_session_id,
                               project={"project_id": getattr(req, "project_id", None),
                                        "project_name": getattr(req, "project_name", "")})

        if is_error:
            # 委派静默化：失败带回 stderr 尾部（人话可行动，不再只有一句 code）
            tail = stderr_buf[-_STDERR_TAIL:].strip()
            detail = final_result[:800]
            if tail and "[stderr]" not in final_result:
                detail = f"{detail}\n[stderr] {tail}"
            yield error_event(f"Claude Code 执行失败: {detail[:2500]}", rid)
        else:
            # T36 C2：done 前发【提问】事件（前端问题卡；原文保留供 resume 续聊）
            for _q in extract_questions(final_result):
                yield question_event(_q, rid, sender="claude")
            # 解析【记住】标记 → 云端写入用户长期记忆（失败静默，不阻塞回复）
            self._flush_memory_markers(req, final_result)
            yield ev_done(final_result, "", rid)

    def _flush_memory_markers(self, req: ChatRequest, text: str) -> None:
        """从回复中提取【记住】行，经云端端点写入用户长期记忆"""
        import re as _re

        facts = []
        for line in text.splitlines():
            m = _re.match(r"^【记住】(.*)$", line.strip())
            if m and m.group(1).strip():
                facts.append(m.group(1).strip())
        if not facts or not self._server_url:
            return
        try:
            base = self._server_url.replace("ws://", "http://").replace("wss://", "https://").rstrip("/")
            # 二合一进程走 tray：server_url/agent_id/token 从 main 传入；
            # 独立桥接进程：agent_token 即设备 secret
            from agent.main import load_identity
            identity = load_identity()
            agent_id = str(getattr(self, "_agent_id", "") or identity.get("agent_id") or "")
            secret = str(getattr(self, "_agent_token", "") or identity.get("agent_secret") or "")
            payload = _urlreq_request_json(base, agent_id, secret, {
                "user_id": int(getattr(req, "user_id", 0) or 0),
                "facts": facts[:20],
            })
            if payload:
                logger.info("记忆标记已写入: %d 条 (user=%s)", len(facts), getattr(req, "user_id", 0))
        except Exception:
            logger.warning("记忆标记写入失败（忽略）", exc_info=True)


def parse_args():
    p = argparse.ArgumentParser(description="小元AI Claude Code 桥接进程")
    p.add_argument("--server-url", default=None, help="云端 WebSocket 地址（默认 wss://cjyuanai.cn）")
    p.add_argument("--agent-id", default=None, help="Agent 唯一标识（机器模式：由安装注册自动获得）")
    p.add_argument("--agent-name", default="Claude Code 桥接", help="Agent 显示名称")
    p.add_argument("--agent-token", default=None,
                   help="Agent 认证凭据（默认：命令行 > 身份文件 > CLAUDE_BRIDGE_TOKEN/AGENT_TOKEN 环境变量）")
    p.add_argument("--sdk", dest="sdk_mode", action="store_true", default=None,
                   help="强制 anthropic SDK 直连模式（P0 审批流：git commit 等 review 级命令走云端审批；凭证缺失自动降级 CLI）")
    p.add_argument("--no-sdk", dest="sdk_mode", action="store_false",
                   help="强制 CLI 模式（关闭 SDK 直连）")
    # 默认（两者都不加）= auto：有 Anthropic 凭证（env/credentials.json）即 SDK，否则 CLI
    args = p.parse_args()
    # 机器模式：未显式指定时回退到安装注册保存的身份，再回退环境变量
    from agent.main import load_identity
    identity = load_identity()
    if not args.agent_id:
        args.agent_id = str(identity.get("agent_id") or socket.gethostname())
    if not args.agent_token:
        args.agent_token = identity.get("agent_secret", "") or \
            os.getenv("CLAUDE_BRIDGE_TOKEN", "") or os.getenv("AGENT_TOKEN", "")
    if not args.server_url:
        args.server_url = identity.get("server_url") or "wss://cjyuanai.cn"
    # S3.3：强制 wss（ws:// 仅允许 localhost 开发 + env 显式豁免）
    from urllib.parse import urlparse as _urlparse
    _host = _urlparse(args.server_url).hostname or ""
    if args.server_url.startswith("ws://") and not (
            _host in ("localhost", "127.0.0.1") and os.getenv("AGENT_ALLOW_INSECURE_WS") == "1"):
        raise SystemExit(f"拒绝明文 ws:// 连接（{args.server_url}）："
                         "本地开发可设 AGENT_ALLOW_INSECURE_WS=1")
    return args


async def main():
    args = parse_args()

    from logging.handlers import RotatingFileHandler
    log_dir = os.path.join(PROJECT_ROOT, "data", "logs")
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler(
                os.path.join(log_dir, "claude_bridge.log"),
                maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8",
            ),
        ],
    )
    logging.getLogger("websockets").setLevel(logging.WARNING)

    # 启动预检：仅当强制 CLI（--no-sdk）时才必须有 claude 可执行文件；
    # auto/SDK 模式可无（凭证缺失运行时自动降级——降级后无 CLI 会报错提示）
    if args.sdk_mode is False and shutil.which(CLAUDE_CLI) is None:
        logger.error("--no-sdk 模式下未找到 Claude Code CLI（claude），请先安装并登录；桥接进程退出")
        return

    handler = ClaudeBridgeHandler(server_url=args.server_url, agent_id=args.agent_id,
                                  agent_token=args.agent_token, sdk_mode=args.sdk_mode)
    client = AgentWSClient(
        server_url=args.server_url,
        agent_id=args.agent_id,
        agent_name=args.agent_name,
        capabilities=["claude_code"],
        agent_token=args.agent_token,
    )
    handler._ws_send = client.send_event
    client.on_chat_request(handler.stream)
    # P0 停止联动：云端「停止生成」→ 杀本机挂起委派（与统筹 B1-11 同通道）
    client.on_stop_request(handler.stop)
    # T37 C1（2026-12-04）：CC 工作目录查询/切换（web/手机 cwd 条）
    # ——set 走 set_project_dir（validate_target 校验：系统目录/盘符根/主目录
    # 拒绝），写 cc_config 后下一轮 spawn 生效；get 直接快照
    def _on_set_cwd(path: str) -> dict:
        from agent.cc_workspace import set_project_dir
        set_project_dir(path)  # 不合法抛 ValueError（ws_client 转 ok=False）
        return _cwd_snapshot()

    client.on_cwd_query(_cwd_snapshot)
    client.on_cwd_set(_on_set_cwd)

    logger.info("=" * 50)
    logger.info("Claude Code 桥接进程启动")
    logger.info("云端地址: %s | Agent ID: %s", args.server_url, args.agent_id)
    logger.info("会话映射: %s", SESSIONS_FILE)
    logger.info("=" * 50)

    loop = asyncio.get_running_loop()
    stop = loop.create_future()

    def _shutdown():
        logger.info("收到退出信号，正在关闭...")
        try:
            n = kill_spawned_tree()  # P0 退出清子进程：tree-kill 残留 claude
            if n:
                logger.info("已终止 %d 个残留 Claude 子进程", n)
        except Exception:
            pass
        stop.set_result(True)

    _signal_ok = False
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _shutdown)
            _signal_ok = True
        except NotImplementedError:
            pass
    if not _signal_ok:
        # Windows fallback: signal.signal + call_soon_threadsafe
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda s, f: loop.call_soon_threadsafe(_shutdown))

    connect_task = asyncio.create_task(client.connect())
    try:
        await stop
    except asyncio.CancelledError:
        pass
    finally:
        await client.disconnect()
        connect_task.cancel()
        try:
            await connect_task
        except asyncio.CancelledError:
            pass
    logger.info("Claude Code 桥接进程已退出")


if __name__ == "__main__":
    asyncio.run(main())
