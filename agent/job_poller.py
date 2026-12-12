"""T61-C2（2026-12-10）本地取活客户端：HTTPS 长轮询作业队列（GitHub runner
同款）——替代 WS 连接循环。

- poll 取活（45s 长轮询挂起，每次轮询即存活证明）→ claim 即执行 →
  stream 流式分块回传（SSE 实时读）→ result 收尾
- 作业并发执行：认领后立即继续轮询——stop_request/RPC 作业不排队等
  长对话（与老 WS 消息循环的并发语义对齐）
- 与 AgentWSClient 同接口（handler 注册 / send_event / send_activity /
  status / connect / disconnect）——agent/main.py 与 tray.py 各一处切换
- 404（旧版本服务器无作业端点）→ 自动回退老 WS 协议；401/403 →
  auth_rejected 停止重连（同 WS 注销兜底口径）
- 退避带 jitter（T62 阶段 0）：sleep [backoff, 1.5×backoff]，
  多端同刻重连不齐射（thundering herd 对策）
"""

import asyncio
import logging
import random
import socket
import time
from typing import Callable, Optional

from yuanai_core.rag import current_user_id, current_request_id, current_session_id
from yuanai_core.core.schemas import (
    ChatRequest, AgentEvent,
    error_event,
)

logger = logging.getLogger(__name__)

RECONNECT_MIN = 1
RECONNECT_MAX = 60
POLL_READ_TIMEOUT = 70.0    # 服务端 hold 45s，读超时留余量
STREAM_BATCH = 20           # 流式事件攒批阈值
STREAM_FLUSH_INTERVAL = 0.4  # 流式刷新周期（s）


class _StreamSink:
    """流式事件缓冲：攒批 POST /{job_id}/stream，按量/按时刷新；seq 本地单调。
    有 HTTP 响应即视为服务端已收到（推进 seq 不重发）；连接类异常重排队
    （避免丢 token）；HTTP 状态异常不重试（防重复 token 污染文本）。"""

    def __init__(self, client: "AgentJobClient", job_id: int):
        self.client = client
        self.job_id = job_id
        self.buffer = []
        self.seq = 0
        self._last_flush = time.monotonic()
        self._flushing = False

    async def push(self, event: AgentEvent):
        self.buffer.append({"type": event.type, "data": event.data,
                            "request_id": event.request_id})
        if (len(self.buffer) >= STREAM_BATCH
                or (time.monotonic() - self._last_flush) >= STREAM_FLUSH_INTERVAL):
            await self.flush()

    async def flush(self, force: bool = False) -> bool:
        """返回 True=本批已确认发出（含 HTTP 非 200 丢弃路径）；False=连接失败
        重排队（未确认，仍有待发事件）——终态 flush 据此决定重试或标 failed"""
        if not self.buffer:
            return True
        if self._flushing:
            return False  # 上一批在飞（重发队列会重排），本轮跳过
        self._flushing = True
        try:
            batch, self.buffer = self.buffer, []
            body = {"events": batch, "seq": self.seq}
            url = f"{self.client._base}/api/v1/agent/jobs/{self.job_id}/stream"
            try:
                r = await self.client._post(url, body, timeout=30)
                self.seq += len(batch)
                if r.status_code != 200:
                    logger.warning("流式回传 HTTP %s（job=%s，已推进 seq 不重发）",
                                   r.status_code, self.job_id)
                return True
            except Exception as e:
                # 连接类失败（未确认服务端收到）→ 事件重排队头，下次 flush 重发
                import httpx
                if isinstance(e, (httpx.HTTPError, OSError, asyncio.TimeoutError)):
                    logger.warning("流式回传失败，重排队: %s", e)
                    self.buffer = batch + self.buffer
                    return False
                raise
        finally:
            self._last_flush = time.monotonic()
            self._flushing = False


class AgentJobClient:
    """Agent 端作业队列客户端（与 AgentWSClient 同接口）"""

    def __init__(
        self,
        server_url: str,
        agent_id: str,
        agent_name: str,
        capabilities: list[str],
        agent_token: str = "",
        on_chat_request: Optional[Callable[[ChatRequest], "AsyncGenerator"]] = None,
        features: Optional[list[str]] = None,
    ):
        self._server_url = server_url
        # 2026-12-12 审查修复：wss 护栏下沉——远程 ws:// 明文拒绝（轮询头携带
        # X-Agent-Secret，明文=凭据泄露）；localhost 例外保留本地联调
        from urllib.parse import urlparse as _urlparse
        _host = _urlparse(server_url).hostname or ""
        if server_url.startswith("ws://") and _host not in ("localhost", "127.0.0.1"):
            raise SystemExit(f"拒绝明文 ws:// 连接（{server_url}）：Agent 凭据经明文传输会被窃取；"
                             "云端连接请使用 wss:// 地址")
        self._base = (server_url.replace("wss://", "https://")
                      .replace("ws://", "http://")).rstrip("/")
        self.agent_id = str(agent_id)
        self.agent_name = agent_name
        self.capabilities = capabilities
        self.features = features or []
        self.agent_token = agent_token
        self._headers = {"X-Agent-Id": self.agent_id,
                         "X-Agent-Secret": str(agent_token or ""),
                         "Content-Type": "application/json"}
        self._on_chat_request = on_chat_request
        self._on_stop_request: Optional[Callable[[str], None]] = None
        self._on_workspace_request = None
        self._on_list_commands: Optional[Callable[[], list]] = None
        self._on_cwd_query: Optional[Callable[[], dict]] = None
        self._on_cwd_set: Optional[Callable[[str], dict]] = None
        self._on_screenshot: Optional[Callable[[int], dict]] = None
        self._on_project_request = None
        self._on_auth_rejected: Optional[Callable[[str], None]] = None
        self._loop = None
        self._http = None
        self._running = False
        self._status = "offline"  # offline | connecting | online | reconnecting
        self._pending_tasks: set[asyncio.Task] = set()
        self._fallback = None     # 404 回退的老 WS 客户端
        # request_id → 流式缓冲（并发作业各归各的队列；send_event 按 rid 路由）
        self._sinks: dict[str, _StreamSink] = {}

    # ── 状态 ─────────────────────────────────────────────────────────────

    @property
    def status(self) -> str:
        """连接状态（TUI v3.0 状态栏 #36 同款口径）；回退 WS 后跟 WS 状态"""
        if self._fallback is not None:
            return self._fallback.status
        return self._status

    # ── 回调注册（与 AgentWSClient 同签名）─────────────────────────────

    def on_stop_request(self, handler):
        self._on_stop_request = handler

    def on_workspace_request(self, handler):
        self._on_workspace_request = handler

    def on_list_commands(self, handler):
        self._on_list_commands = handler

    def on_cwd_query(self, handler):
        self._on_cwd_query = handler

    def on_cwd_set(self, handler):
        self._on_cwd_set = handler

    def on_screenshot(self, handler):
        self._on_screenshot = handler

    def on_project_request(self, handler):
        self._on_project_request = handler

    def on_auth_rejected(self, handler):
        self._on_auth_rejected = handler

    def on_chat_request(self, handler):
        self._on_chat_request = handler

    # ── 连接循环 ─────────────────────────────────────────────────────────

    def _hello_payload(self) -> dict:
        """hello 注册（同 WS hello 口径 + 机器名供云端 last_seen 落库）"""
        return {
            "agent_name": self.agent_name,
            "capabilities": self.capabilities,
            "features": self.features,
            "machine_name": socket.gethostname(),
        }

    async def _post(self, url: str, body: dict, timeout: Optional[float] = None):
        import httpx
        if self._http is None:
            self._http = httpx.AsyncClient(
                timeout=httpx.Timeout(connect=15, read=POLL_READ_TIMEOUT,
                                      write=30, pool=15))
        return await self._http.post(url, json=body, headers=self._headers,
                                     timeout=timeout)

    async def connect(self):
        self._loop = asyncio.get_running_loop()
        self._running = True
        backoff = RECONNECT_MIN

        while self._running:
            try:
                self._status = "connecting"
                resp = await self._post(
                    f"{self._base}/api/v1/agent/jobs/poll",
                    {"hello": self._hello_payload()})
                code = resp.status_code

                if code == 404:
                    # 云端还是旧版本（无作业端点）→ 回退老 WS 协议
                    logger.warning("云端无作业端点（旧版本服务器）→ 回退 WS 协议")
                    await self._fallback_to_ws()
                    return
                if code in (401, 403):
                    # T3 注销兜底同款：设备凭据被拒（注销/解绑/冻结）→ 停止重连
                    logger.warning("云端拒绝设备凭据（HTTP %s），停止重连等待重新配对", code)
                    if self._on_auth_rejected:
                        try:
                            self._on_auth_rejected(str(code))
                        except Exception as ex:
                            logger.warning("auth_rejected 回调异常: %s", ex)
                    self._running = False
                    return
                if code != 200:
                    raise ConnectionError(f"作业轮询 HTTP {code}")

                self._status = "online"
                backoff = RECONNECT_MIN
                job = (resp.json() or {}).get("job")
                if job:
                    # 认领即执行（后台任务并发），立刻继续轮询——
                    # stop_request/RPC 不排队等长对话
                    self._track_task(self._run_job(job))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                if not self._running:
                    return
                logger.warning("作业轮询异常: %s", e)
                self._status = "reconnecting"
                # T62 阶段 0：jitter 退避（[backoff, 1.5×backoff]），多端重连不齐射
                await asyncio.sleep(backoff + random.uniform(0, backoff * 0.5))
                backoff = min(backoff * 2, RECONNECT_MAX)

    async def _fallback_to_ws(self):
        """云端无作业端点 → 建老 WS 客户端接全部回调（一次切换，长期兼容）"""
        from agent.ws_client import AgentWSClient
        ws = AgentWSClient(
            server_url=self._server_url,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            capabilities=self.capabilities,
            agent_token=self.agent_token,
            on_chat_request=self._on_chat_request,
            features=self.features,
        )
        ws.on_stop_request(self._on_stop_request)
        ws.on_workspace_request(self._on_workspace_request)
        ws.on_list_commands(self._on_list_commands)
        ws.on_cwd_query(self._on_cwd_query)
        ws.on_cwd_set(self._on_cwd_set)
        ws.on_screenshot(self._on_screenshot)
        ws.on_project_request(self._on_project_request)
        ws.on_auth_rejected(self._on_auth_rejected)
        self._fallback = ws
        self._status = "offline"
        await ws.connect()

    # ── 作业执行 ─────────────────────────────────────────────────────────

    async def _run_job(self, job: dict):
        job_id = job.get("job_id")
        kind = job.get("kind", "")
        payload = job.get("payload") or {}
        rid = job.get("request_id") or ""
        logger.info("认领作业 job=%s kind=%s", job_id, kind)
        try:
            if kind == "chat_request":
                await self._run_chat_job(job_id, rid, payload)
                return
            result = await self._dispatch(job_id, rid, kind, payload)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("作业执行异常 job=%s kind=%s: %s", job_id, kind, e, exc_info=True)
            result = {"ok": False, "detail": f"执行失败：{type(e).__name__}"}
            await self._post_result(job_id, "failed", result, str(e)[:500])
        else:
            await self._post_result(job_id, "done", result, "")

    async def _dispatch(self, job_id: int, rid: str, kind: str, payload: dict) -> dict:
        """非流式作业分发（同 WS 各 handler 口径）"""
        if kind == "stop_request":
            # B1-12 停止联动：云端转发用户「停止生成」→ 终止本机脚本子进程
            target = str(payload.get("request_id", ""))
            if self._on_stop_request and target:
                try:
                    self._on_stop_request(target)
                except Exception as e:
                    logger.warning("stop 回调异常: %s", e)
            return {"ok": True}

        if kind == "workspace_request":
            handler = self._on_workspace_request
            try:
                return handler(str(payload.get("op", "")), payload.get("payload") or {}) \
                    if handler else {"ok": False, "detail": "本机未启用工作台能力"}
            except Exception as e:
                logger.warning("workspace 回调异常: %s", e)
                return {"ok": False, "detail": f"处理失败：{type(e).__name__}"}

        if kind == "list_commands":
            commands = []
            try:
                commands = self._on_list_commands() if self._on_list_commands else []
            except Exception as e:
                logger.warning("list_commands 回调异常: %s", e)
            return {"commands": commands or []}

        if kind in ("get_cwd", "set_cwd"):
            return await self._cwd_result(kind, payload)

        if kind == "take_screenshot":
            return await self._screenshot_result(payload)

        if kind in ("create_project", "switch_project"):
            result = {"ok": False, "path": "", "created": False,
                      "detail": "本机未启用项目工作台能力"}
            try:
                handler = self._on_project_request
                if handler:
                    r = handler(kind, payload.get("project_id"),
                                str(payload.get("name", ""))) or {}
                    result = {"ok": bool(r.get("ok")),
                              "path": str(r.get("path") or ""),
                              "created": bool(r.get("created")),
                              "detail": str(r.get("detail") or "")}
            except Exception as e:
                logger.warning("项目请求回调异常: %s", e)
                result = {"ok": False, "path": "", "created": False,
                          "detail": f"处理失败：{type(e).__name__}"}
            return result

        return {"ok": False, "detail": f"未知作业类型: {kind}"}

    async def _cwd_result(self, kind: str, payload: dict) -> dict:
        """工作目录查询/切换（同 ws_client._handle_cwd 口径）"""
        result = {"ok": False, "cwd": "", "is_git": False, "branch": "",
                  "detail": "本机未启用工作目录能力"}
        try:
            if kind == "get_cwd":
                handler = self._on_cwd_query
                if handler:
                    snap = handler() or {}
                    result = {"ok": True, "detail": "",
                              "cwd": snap.get("cwd", ""),
                              "is_git": bool(snap.get("is_git")),
                              "branch": str(snap.get("branch", ""))}
            else:  # set_cwd
                handler = self._on_cwd_set
                if handler:
                    path = str(payload.get("path", ""))
                    try:
                        snap = handler(path) or {}
                        result = {"ok": True, "detail": "",
                                  "cwd": snap.get("cwd", ""),
                                  "is_git": bool(snap.get("is_git")),
                                  "branch": str(snap.get("branch", ""))}
                    except ValueError as e:
                        result = {"ok": False, "cwd": "", "is_git": False,
                                  "branch": "", "detail": str(e)}
        except Exception as e:
            logger.warning("cwd 回调异常: %s", e)
            result = {"ok": False, "cwd": "", "is_git": False,
                      "branch": "", "detail": f"处理失败：{type(e).__name__}"}
        return result

    async def _screenshot_result(self, payload: dict) -> dict:
        """屏幕截图（同 ws_client._handle_screenshot 口径；mss 走线程池）"""
        monitor = 0
        try:
            monitor = int(payload.get("monitor", 0) or 0)
        except (TypeError, ValueError):
            pass
        handler = self._on_screenshot
        if handler is None:
            from agent.screen_capture import capture_for_ws
            handler = capture_for_ws
        try:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(None, handler, monitor)
            if not isinstance(result, dict):
                result = {"ok": False, "detail": "本机返回异常"}
            result.setdefault("ok", False)
        except Exception as e:
            logger.warning("截图回调异常: %s", e)
            result = {"ok": False, "detail": f"截图失败：{type(e).__name__}"}
        return result

    async def _run_chat_job(self, job_id: int, request_id: str, payload: dict):
        """流式对话作业：ChatRequest 重建（信封/意图决策全字段）→ 事件经
        sink 分批 POST /stream → 终态 result。异常 → error 事件 + failed 终态
        （SSE 桥在 error 事件终止，与 WS 口径一致）。"""
        req = ChatRequest(
            request_id=request_id,
            session_id=payload.get("session_id", ""),
            user_id=payload.get("user_id", 0),
            messages=payload.get("messages", []),
            images=payload.get("images", []),
            mode=payload.get("mode", ""),
            reasoning_effort=payload.get("reasoning_effort", "low"),
            target_agent=payload.get("target_agent", ""),
            decision=payload.get("decision"),
            envelopes=payload.get("envelopes", []),
            intent_decision=payload.get("intent_decision"),
            project_id=payload.get("project_id"),
            project_name=payload.get("project_name", ""),
        )
        if req.user_id:
            current_user_id.set(req.user_id)
        current_request_id.set(request_id)
        current_session_id.set(req.session_id or "")
        from yuanai_core.core.lc import current_reasoning_effort
        if req.reasoning_effort in ("low", "medium", "high"):
            current_reasoning_effort.set(req.reasoning_effort)

        sink = _StreamSink(self, job_id)
        self._sinks[request_id] = sink
        failed = None
        try:
            if not self._on_chat_request:
                await sink.push(error_event("Agent 未配置对话处理器", request_id))
            else:
                try:
                    async for event in self._on_chat_request(req):
                        await sink.push(event)
                except Exception as e:
                    logger.error("对话处理异常: %s", e, exc_info=True)
                    failed = str(e)
                    await sink.push(error_event(str(e), request_id))
        finally:
            # 末批 flush 兜底（2026-12-11 截断排查）：连接失败重排队后最多重试 3
            # 次补发——此前重排队的尾部事件（可能含 done）无人再发，SSE 桥干等
            # 300s 报「响应中断」，前端只见半截回答；仍失败则标 failed（失败
            # 可感知：桥接走 error 事件终止，而不是假 done + 丢尾）
            ok = await sink.flush(force=True)
            for _ in range(3):
                if ok:
                    break
                await asyncio.sleep(1.0)
                ok = await sink.flush(force=True)
            self._sinks.pop(request_id, None)
            if not ok and failed is None:
                failed = "流式回传失败：服务端未收到完整回答"
            await self._post_result(job_id, "failed" if failed else "done",
                                    {"ok": failed is None}, failed or "")

    async def _post_result(self, job_id: int, status: str, result: dict, error: str):
        url = f"{self._base}/api/v1/agent/jobs/{job_id}/result"
        body = {"status": status, "result": result or {}, "error": error or ""}
        try:
            r = await self._post(url, body, timeout=30)
            if r.status_code != 200:
                logger.warning("作业结果回传 HTTP %s（job=%s）", r.status_code, job_id)
        except Exception as e:
            logger.warning("作业结果回传失败（job=%s）: %s", job_id, e)

    # ── 事件上报（同 ws_client 的同步入口语义）──────────────────────────

    def _track_task(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._pending_tasks.add(task)

        def _done(t: asyncio.Task):
            self._pending_tasks.discard(t)
            if not t.cancelled() and t.exception():
                logger.error("后台任务异常", exc_info=t.exception())
        task.add_done_callback(_done)
        return task

    def _submit(self, coro):
        """主循环内直接 track；跨线程经 call_soon_threadsafe 投递（同 ws 口径）"""
        try:
            asyncio.get_running_loop()
            self._track_task(coro)
        except RuntimeError:
            main_loop = self._loop
            if main_loop and main_loop.is_running():
                main_loop.call_soon_threadsafe(lambda: self._track_task(coro))

    async def _sink_push(self, request_id: str, event: AgentEvent):
        sink = self._sinks.get(request_id)
        if sink is not None:
            await sink.push(event)

    def send_event(self, event: AgentEvent):
        """从同步上下文发送任意事件（工具内 progress/审批心跳，fire-and-forget）。
        按 request_id 路由进对应作业的流式缓冲；无在飞作业则丢弃（作业协议
        无主动通道）。"""
        if self._fallback is not None:
            self._fallback.send_event(event)
            return
        self._submit(self._sink_push(event.request_id or "", event))

    async def _post_activity(self, body: dict):
        if self._http is None:
            return  # 连接未建立，丢弃（尽力而为上报）
        try:
            await self._post(f"{self._base}/api/v1/agent/activity", body, timeout=10)
        except Exception:
            pass

    def send_activity(self, event: AgentEvent):
        """活动状态 → REST /agent/activity（O1 端点，设备凭据自鉴权）"""
        if self._fallback is not None:
            self._fallback.send_activity(event)
            return
        data = event.data if isinstance(event.data, dict) else {}
        body = {"message": str(data.get("message", ""))[:120],
                "detail": str(data.get("detail", ""))[:120]}
        self._submit(self._post_activity(body))

    async def disconnect(self):
        """断开连接"""
        self._running = False
        if self._fallback is not None:
            await self._fallback.disconnect()
            return
        for task in list(self._pending_tasks):
            task.cancel()
        if self._pending_tasks:
            await asyncio.gather(*self._pending_tasks, return_exceptions=True)
        if self._http:
            try:
                await self._http.aclose()
            except Exception:
                pass
            self._http = None
