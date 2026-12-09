"""Agent WebSocket 客户端：连接云端 Hub，收发消息"""

import asyncio
import json
import logging
from typing import AsyncGenerator, Callable, Optional

from websockets import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from yuanai_core.rag import current_user_id, current_request_id, current_session_id
from yuanai_core.core.schemas import (
    ChatRequest, AgentEvent,
    error_event,
)

logger = logging.getLogger(__name__)

RECONNECT_MIN = 1
RECONNECT_MAX = 60


class AgentWSClient:
    """Agent 端 WebSocket 客户端"""

    def __init__(
        self,
        server_url: str,
        agent_id: str,
        agent_name: str,
        capabilities: list[str],
        agent_token: str = "",
        on_chat_request: Optional[Callable[[ChatRequest], AsyncGenerator[AgentEvent, None]]] = None,
        features: Optional[list[str]] = None,
    ):
        self.server_url = server_url
        self.agent_id = agent_id
        self.agent_name = agent_name
        self.capabilities = capabilities
        # T30 P2-10 能力协商：hello 独立 features 键（不进 capabilities 防污染
        # 前端能力标签）；云端仅对声明 AGENT_FEATURE_CLOUD_INTENT 的端生成
        # 意图决策。默认空=旧行为（云端零成本）
        self.features = features or []
        self.agent_token = agent_token
        self._on_chat_request = on_chat_request
        self._on_stop_request: Optional[Callable[[str], None]] = None
        self._on_auth_rejected: Optional[Callable[[str], None]] = None
        self._loop = None  # 主事件循环（send_event 跨线程投递用）
        self._ws = None
        self._running = False
        self._status = "offline"  # offline | connecting | online | reconnecting
        self._pending_tasks: set[asyncio.Task] = set()

    @property
    def status(self) -> str:
        """连接状态（终端 TUI v3.0 状态栏在线点 #36 2026-11-12）：
        offline | connecting | online | reconnecting"""
        return self._status

    def _track_task(self, coro) -> asyncio.Task:
        """创建已追踪的 Task，异常时自动记录日志"""
        task = asyncio.create_task(coro)
        self._pending_tasks.add(task)

        def _done(t: asyncio.Task):
            self._pending_tasks.discard(t)
            if not t.cancelled() and t.exception():
                logger.error("后台任务异常", exc_info=t.exception())
        task.add_done_callback(_done)
        return task

    def on_stop_request(self, handler: Callable[[str], None]):
        """注册停止请求回调（request_id → 终止该请求的脚本子进程）"""
        self._on_stop_request = handler

    def on_workspace_request(self, handler):
        """注册工作台请求回调（T26 2026-11-23：op + payload → dict 响应）"""
        self._on_workspace_request = handler

    def on_list_commands(self, handler: Callable[[], list]):
        """注册斜杠命令清单回调（T36 2026-12-04：web/手机输入框 / 浮层数据源
        ——本机 .claude/commands 只有本机知道，云端经 list_commands 查询）"""
        self._on_list_commands = handler

    def on_cwd_query(self, handler: Callable[[], dict]):
        """注册工作目录查询回调（T37 C1 2026-12-04：CC 窗口 cwd 条数据源——
        返回 {"cwd","is_git","branch"}；云端经 get_cwd 查询）"""
        self._on_cwd_query = handler

    def on_cwd_set(self, handler: Callable[[str], dict]):
        """注册工作目录切换回调（T37 C1：云端 set_cwd → 本机写 cc_config；
        返回 {"ok","cwd","detail"}；handler 抛 ValueError → 回 ok=False）"""
        self._on_cwd_set = handler

    def on_screenshot(self, handler: Callable[[int], dict]):
        """注册屏幕截图回调（T41 2026-12-05：Agent 页「屏幕监控」卡数据源——
        云端 take_screenshot → 本机 mss 抓取；返回 {ok,image,width,height,
        monitors,detail}。未注册时 ws_client 内置 screen_capture 兜底实现。"""
        self._on_screenshot = handler

    def on_auth_rejected(self, handler: Callable[[str], None]):
        """注册凭据被拒回调（T3 注销兜底：账号注销/设备解绑/冻结 → 握手 401/403）
        ——云端凭据永久失效，盲重连无意义：通知托盘引导重新注册并停止连接循环"""
        self._on_auth_rejected = handler

    def on_project_request(self, handler):
        """注册项目工作台请求回调（T56 2026-12-09：create_project/switch_project
        ——云端 POST /agent/projects → 本机 ensure_project 建文件夹 / 切目录；
        handler(kind, project_id, name) → {"ok","path","created","detail"}）"""
        self._on_project_request = handler

    def on_chat_request(
        self, handler: Callable[[ChatRequest], AsyncGenerator[AgentEvent, None]]
    ):
        """注册对话请求处理器"""
        self._on_chat_request = handler

    def _hello_payload(self) -> dict:
        """hello 注册消息（T30 P2-10 能力协商：features 独立键，
        不进 capabilities 防污染前端能力标签）"""
        return {
            "type": "hello",
            "data": {
                "agent_name": self.agent_name,
                "capabilities": self.capabilities,
                "features": self.features,
            },
        }

    async def connect(self):
        """建立 WebSocket 连接并进入消息循环"""
        self._loop = asyncio.get_running_loop()
        self._running = True
        backoff = RECONNECT_MIN

        while self._running:
            try:
                url = f"{self.server_url}/api/v1/agent/ws/agent/{self.agent_id}"
                # S3.3：agent_secret 走 Authorization 头（不落 URL/日志）；
                # 云端仍保留 ?token= 兜底一个版本（老客户端平滑过渡）
                # 2026-10-19 修复：secret 只走 Authorization 头——此前仍拼 ?token=
                # 进 URL（代理日志/历史记录泄露凭据面）
                extra_headers = None
                if self.agent_token:
                    extra_headers = {"Authorization": f"Bearer {self.agent_token}"}
                self._status = "connecting"
                logger.info("正在连接云端: %s/api/v1/agent/ws/agent/%s", self.server_url, self.agent_id)
                # 应用层心跳（2026-11-08 修复「合盖断连后永不重连」）：ping_interval
                # 20s + ping_timeout 10s——笔记本睡眠唤醒后旧 TCP 半开，无心跳时
                # 消息循环永远等不到数据也不报错（本地以为在线、云端已踢）；
                # 有心跳则 30s 内 pong 超时抛 ConnectionClosed → 走重连循环。
                # open_timeout 防唤醒后网络未就绪时 TCP/DNS 长时间阻塞
                self._ws = await connect(url, ping_interval=20, ping_timeout=10,
                                         open_timeout=15, additional_headers=extra_headers)

                # 发送注册消息
                await self._ws.send(json.dumps(self._hello_payload(), ensure_ascii=False))
                self._status = "online"
                logger.info("已连接到云端，Agent: %s，能力: %s", self.agent_name, self.capabilities)
                backoff = RECONNECT_MIN

                # 消息循环
                async for raw in self._ws:
                    try:
                        msg = json.loads(raw)
                    except json.JSONDecodeError:
                        logger.warning("无法解析消息: %s", raw[:200])
                        continue

                    msg_type = msg.get("type", "")

                    if msg_type == "ping":
                        await self._ws.send(json.dumps({"type": "pong"}))
                        continue

                    if msg_type == "chat_request":
                        self._track_task(self._handle_chat_request(msg))
                    elif msg_type == "stop_request":
                        # B1-12 停止联动：云端转发用户「停止生成」→ 终止本机脚本子进程
                        rid = msg.get("request_id", "")
                        logger.info("收到停止请求: %s", rid[:8] if rid else "(空)")
                        if self._on_stop_request and rid:
                            try:
                                self._on_stop_request(rid)
                            except Exception as e:
                                logger.warning("stop 回调异常: %s", e)
                    elif msg_type == "workspace_request":
                        # T26（2026-11-23）：工作台文件浏览器——处理并回 workspace_response
                        wid = msg.get("request_id", "")
                        handler = getattr(self, "_on_workspace_request", None)
                        try:
                            result = handler(msg.get("op", ""), msg.get("payload") or {}) \
                                if handler else {"ok": False, "detail": "本机未启用工作台能力"}
                            await self._ws.send(json.dumps({
                                "type": "workspace_response",
                                "request_id": wid, "result": result or {},
                            }))
                        except Exception as e:
                            logger.warning("workspace 回调异常: %s", e)
                            try:
                                await self._ws.send(json.dumps({
                                    "type": "workspace_response",
                                    "request_id": wid,
                                    "result": {"ok": False, "detail": f"处理失败：{type(e).__name__}"},
                                }))
                            except Exception:
                                pass
                    elif msg_type == "list_commands":
                        # T36（2026-12-04）：斜杠命令清单查询
                        await self._handle_list_commands(msg)
                    elif msg_type in ("get_cwd", "set_cwd"):
                        # T37 C1（2026-12-04）：CC 工作目录查询/切换——回 cwd_response
                        await self._handle_cwd(msg)
                    elif msg_type == "take_screenshot":
                        # T41（2026-12-05）：屏幕截图——回 screenshot_response
                        await self._handle_screenshot(msg)
                    elif msg_type in ("create_project", "switch_project"):
                        # T56（2026-12-09）：项目工作台——建文件夹/切目录，回 project_response
                        await self._handle_project(msg)
                    else:
                        logger.debug("未知消息类型: %s", msg_type)

            except InvalidStatus as e:
                # T3 注销兜底（2026-11-09）：HTTP 401/403 = 设备凭据被拒
                # （账号注销/设备解绑/冻结）——重连永远无意义，通知托盘引导
                # 重新注册后停止连接循环；其余 4xx/5xx 走通用重连
                code = int(getattr(getattr(e, "response", None), "status_code", 0))
                if code in (401, 403):
                    logger.warning("云端拒绝设备凭据（HTTP %s），停止重连等待重新注册", code)
                    if self._on_auth_rejected:
                        try:
                            self._on_auth_rejected(str(code))
                        except Exception as ex:
                            logger.warning("auth_rejected 回调异常: %s", ex)
                    self._running = False
                    return
                logger.warning("WS 握手被拒（HTTP %s），稍后重连", code)
            except (ConnectionClosed, OSError) as e:
                logger.warning("WebSocket 断开: %s", e)
            except Exception as e:
                logger.error("WebSocket 异常: %s", e, exc_info=True)
            finally:
                self._ws = None
                if self._running:
                    self._status = "reconnecting"
                    logger.info("将在 %ds 后重连...", backoff)
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, RECONNECT_MAX)

    async def _handle_list_commands(self, msg: dict):
        """T36（2026-12-04）：斜杠命令清单——回 command_list 事件
        （request_id 关联，云端 pending 队列收）；回调异常降级空清单"""
        rid = msg.get("request_id", "")
        handler = getattr(self, "_on_list_commands", None)
        commands = []
        try:
            commands = handler() if handler else []
        except Exception as e:
            logger.warning("list_commands 回调异常: %s", e)
        if self._ws:
            try:
                await self._ws.send(json.dumps({
                    "type": "command_list",
                    "request_id": rid,
                    "data": {"commands": commands or []},
                }, ensure_ascii=False))
            except Exception:
                pass

    async def _handle_cwd(self, msg: dict):
        """T37 C1（2026-12-04）：工作目录查询/切换——回 cwd_response 事件
        （request_id 关联，云端 pending 队列收）。回调未注册/异常 → ok=False
        + detail 人话（云端降级「本机未启用」），绝不拖垮消息循环。"""
        rid = msg.get("request_id", "")
        msg_type = msg.get("type", "")
        result = {"ok": False, "cwd": "", "is_git": False, "branch": "", "detail": "本机未启用工作目录能力"}
        try:
            if msg_type == "get_cwd":
                handler = getattr(self, "_on_cwd_query", None)
                if handler:
                    snap = handler() or {}
                    result = {"ok": True, "detail": "",
                              "cwd": snap.get("cwd", ""),
                              "is_git": bool(snap.get("is_git")),
                              "branch": str(snap.get("branch", ""))}
            else:  # set_cwd
                handler = getattr(self, "_on_cwd_set", None)
                if handler:
                    path = str(msg.get("path", ""))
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
        if self._ws:
            try:
                await self._ws.send(json.dumps({
                    "type": "cwd_response",
                    "request_id": rid,
                    "data": result,
                }, ensure_ascii=False))
            except Exception:
                pass

    async def _handle_screenshot(self, msg: dict):
        """T41（2026-12-05）：屏幕截图——回 screenshot_response 事件
        （request_id 关联，云端 pending 队列收）。mss 抓取是阻塞操作，
        走线程池不拖消息循环；未注册回调时用 screen_capture 内置实现；
        任何异常 → ok=False + 人话 detail，绝不拖垮消息循环。"""
        rid = msg.get("request_id", "")
        monitor = 0
        try:
            monitor = int(msg.get("monitor", 0) or 0)
        except (TypeError, ValueError):
            pass
        handler = getattr(self, "_on_screenshot", None)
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
        if self._ws:
            try:
                await self._ws.send(json.dumps({
                    "type": "screenshot_response",
                    "request_id": rid,
                    "data": result,
                }, ensure_ascii=False))
            except Exception:
                pass

    async def _handle_project(self, msg: dict):
        """T56（2026-12-09）：create_project/switch_project——回 project_response
        事件（request_id 关联，云端 pending 队列收）。回调未注册/异常 →
        ok=False + 人话 detail（云端创建降级 best-effort 提示），绝不拖垮
        消息循环。"""
        rid = msg.get("request_id", "")
        result = {"ok": False, "path": "", "created": False,
                  "detail": "本机未启用项目工作台能力"}
        try:
            handler = getattr(self, "_on_project_request", None)
            if handler:
                r = handler(msg.get("type", "create_project"),
                            msg.get("project_id"), str(msg.get("name", ""))) or {}
                result = {"ok": bool(r.get("ok")),
                          "path": str(r.get("path") or ""),
                          "created": bool(r.get("created")),
                          "detail": str(r.get("detail") or "")}
        except Exception as e:
            logger.warning("项目请求回调异常: %s", e)
            result = {"ok": False, "path": "", "created": False,
                      "detail": f"处理失败：{type(e).__name__}"}
        if self._ws:
            try:
                await self._ws.send(json.dumps({
                    "type": "project_response",
                    "request_id": rid,
                    "data": result,
                }, ensure_ascii=False))
            except Exception:
                pass

    async def _handle_chat_request(self, msg: dict):
        """处理云端发来的对话请求，将 Agent 事件逐个回传"""
        request_id = msg.get("request_id", "")
        logger.info("收到对话请求: %s", request_id)

        req = ChatRequest(
            request_id=request_id,
            session_id=msg.get("session_id", ""),
            user_id=msg.get("user_id", 0),
            messages=msg.get("messages", []),
            images=msg.get("images", []),
            mode=msg.get("mode", ""),
            reasoning_effort=msg.get("reasoning_effort", "low"),
            target_agent=msg.get("target_agent", ""),
            decision=msg.get("decision"),
            envelopes=msg.get("envelopes", []),  # 信封协议（易漏点：手工重建必须显式补）
            # T30 P2-10 C4（2026-12-01）：云端第一跳意图决策透传
            # （易漏点同上；缺失 → None → 本地 legacy 分类逐字节等价）
            intent_decision=msg.get("intent_decision"),
            # T56（2026-12-09）：项目工作台——请求所属项目（云端已解析 name）
            project_id=msg.get("project_id"),
            project_name=msg.get("project_name", ""),
        )

        # 设置当前用户，使 memory / knowledge 等工具能正确隔离用户数据
        if req.user_id:
            current_user_id.set(req.user_id)
        current_request_id.set(request_id)
        current_session_id.set(req.session_id or "")
        # 推理强度开关（聊天框 low/high）：本请求内 get_llm 自动生效
        from yuanai_core.core.lc import current_reasoning_effort
        if req.reasoning_effort in ("low", "medium", "high"):
            current_reasoning_effort.set(req.reasoning_effort)

        if not self._on_chat_request:
            await self._send(error_event("Agent 未配置对话处理器", request_id))
            return

        try:
            async for event in self._on_chat_request(req):
                await self._send(event)
        except Exception as e:
            logger.error("对话处理异常: %s", e, exc_info=True)
            await self._send(error_event(str(e), request_id))

    async def _send(self, event: AgentEvent):
        """发送事件到云端"""
        if self._ws:
            try:
                payload = json.dumps({
                    "type": event.type,
                    "data": event.data,
                    "request_id": event.request_id,
                }, ensure_ascii=False)
                await self._ws.send(payload)
            except Exception as e:
                logger.error("发送事件失败: %s", e)

    def send_activity(self, event: AgentEvent):
        """从同步上下文发送活动事件（fire-and-forget）"""
        try:
            loop = asyncio.get_running_loop()
            self._track_task(self._send(event))
        except RuntimeError:
            pass  # 不在事件循环中，忽略

    def send_event(self, event: AgentEvent):
        """从同步上下文发送任意事件（如工具内的 progress 心跳，fire-and-forget）。

        2026-10-19 修复：此前非事件循环线程直接 pass 丢弃——registry 读线程/
        自动化心跳线程的 progress 全部静默丢失，SSE 300s 超时心跳失效。
        改为 run_coroutine_threadsafe 投递到主循环（无主循环则忽略）。"""
        try:
            loop = asyncio.get_running_loop()
            self._track_task(self._send(event))
        except RuntimeError:
            try:
                main_loop = self._loop
                if main_loop and main_loop.is_running():
                    main_loop.call_soon_threadsafe(
                        lambda: self._track_task(self._send(event)))
            except Exception:
                pass  # 极端情况：连主循环都没了，丢弃

    async def disconnect(self):
        """断开连接"""
        self._running = False
        for task in list(self._pending_tasks):
            task.cancel()
        if self._pending_tasks:
            await asyncio.gather(*self._pending_tasks, return_exceptions=True)
        if self._ws:
            await self._ws.close()
