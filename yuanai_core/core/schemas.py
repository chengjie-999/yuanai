"""云边消息协议：云端↔Agent（WebSocket）和 云端↔前端（SSE）"""

from __future__ import annotations
import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ═══════════════════════════════════════════════════════════════
# WebSocket: 云端 → 本地 Agent
# ═══════════════════════════════════════════════════════════════

@dataclass
class ChatRequest:
    """云端转发给本地 Agent 的用户对话请求"""
    type: str = "chat_request"
    request_id: str = ""
    session_id: str = ""
    user_id: int = 0
    messages: List[Dict[str, Any]] = field(default_factory=list)
    images: List[str] = field(default_factory=list)
    mode: str = ""  # 处理模式："claude" = 本机 Claude Code 桥接；空 = 统筹 Agent
    reasoning_effort: str = "low"  # 推理强度（聊天框开关）：low / high
    target_agent: str = ""  # @指定智能体：analysis/collection/automation/claude/orchestrator
    decision: Optional[Dict[str, Any]] = None  # 审批决议（Claude 桥接）：{"decision_id", "approve"} | None
    # T30 P2-10（2026-12-01）：云端第一跳意图决策（仅新 exe 声明
    # cloud_intent_v1 feature 后云端才下发；None = 旧 payload → 本地
    # legacy 分类）。内部 WS 字段，不进浏览器协议（api/v1/models.py）
    intent_decision: Optional[Dict[str, Any]] = None
    # 消息信封（与 messages 等长对齐，i 位置 = 第 i 条消息的身份元数据）：
    # {"sender","recipient","turn","type"}；空 list = 旧前端无信封（视图滤波退化直通）
    envelopes: List[Dict[str, Any]] = field(default_factory=list)
    # T56 项目工作台（2026-12-09）：请求所属项目。project_name 由云端按
    # project_id 查注册表解析后一并下发——机器侧只做 ensure_project 幂等
    # 就绪 + 名校验（云边双守），不持有 DB。无项目请求两项为空 → 回落全局目录
    project_id: Optional[int] = None
    project_name: str = ""

    def __post_init__(self):
        if not self.request_id:
            self.request_id = str(uuid.uuid4())


@dataclass
class HeartbeatRequest:
    """云端心跳 ping"""
    type: str = "ping"


# ═══════════════════════════════════════════════════════════════
# WebSocket: 本地 Agent → 云端
# ═══════════════════════════════════════════════════════════════

@dataclass
class AgentEvent:
    """Agent 回传给云端的流式事件基类"""
    type: str
    data: Any
    request_id: str = ""


def token(text: str, request_id: str = "") -> AgentEvent:
    return AgentEvent(type="token", data=text, request_id=request_id)


def reasoning(text: str, request_id: str = "") -> AgentEvent:
    return AgentEvent(type="reasoning", data=text, request_id=request_id)


def tool_start(name: str, request_id: str = "", sender: str = "", args=None) -> AgentEvent:
    """工具开始事件；sender = 工具归属 Agent（信封协议，空串=旧行为前端兜底推断）
    args = 工具参数（JSON 串截断 500 字符，前端工具卡展示「它执行了什么」）"""
    data = {"name": name}
    if args is not None:
        try:
            data["args"] = json.dumps(args, ensure_ascii=False, default=str)[:500]
        except Exception:
            pass
    if sender:
        data["sender"] = sender
    return AgentEvent(type="tool_start", data=data, request_id=request_id)


def tool_end(name: str, output: str, request_id: str = "", sender: str = "",
             is_error: bool = False, args=None) -> AgentEvent:
    data = {"name": name, "output": output}
    if args is not None:
        try:
            data["args"] = json.dumps(args, ensure_ascii=False, default=str)[:500]
        except Exception:
            pass
    if sender:
        data["sender"] = sender
    if is_error:
        data["is_error"] = True  # B0：脚本失败态（工具卡红色失败显示）
    return AgentEvent(type="tool_end", data=data, request_id=request_id)


def image_event(data_url: str, request_id: str = "") -> AgentEvent:
    return AgentEvent(type="image", data=data_url, request_id=request_id)


def done(display_content: str, reasoning_content: str = "", request_id: str = "") -> AgentEvent:
    return AgentEvent(
        type="done",
        data={"display_content": display_content, "reasoning_content": reasoning_content},
        request_id=request_id,
    )


def dashboard_event(session_id: str, request_id: str = "", dashboard_html: str = "") -> AgentEvent:
    """分析大屏事件；dashboard_html 非空 = A 看板缓存链接（前端开轻量页 /chat/agent/board）"""
    data = {"session_id": session_id}
    if dashboard_html:
        data["dashboard_html"] = dashboard_html
    return AgentEvent(type="dashboard", data=data, request_id=request_id)


def html_event(url: str, request_id: str = "") -> AgentEvent:
    """交互式 HTML 图表（plotly 等），前端以 iframe 渲染"""
    return AgentEvent(type="html", data={"url": url}, request_id=request_id)


def error_event(message: str, request_id: str = "") -> AgentEvent:
    return AgentEvent(type="error", data=message, request_id=request_id)


def progress(current: int, total: int, message: str = "", request_id: str = "",
             sender: str = "") -> AgentEvent:
    """进度事件；sender = 归属 Agent（T30 P0-2：委派子 Agent 的进度心跳带
    sender 供云端归入对应通话记录，空串=统筹自身工具进度，旧行为不变）"""
    data = {"current": current, "total": total, "message": message}
    if sender:
        data["sender"] = sender
    return AgentEvent(type="progress", data=data, request_id=request_id)


def sender_event(sender: str, request_id: str = "") -> AgentEvent:
    """通知前端后续 token 归属的 Agent 身份（如 claude 桥接）"""
    return AgentEvent(type="agent", data={"sender": sender}, request_id=request_id)


def approval_event(decision_id: str, tool_name: str, command: str, cwd: str = "", request_id: str = "") -> AgentEvent:
    """待审批操作卡片（Claude 桥接 review 级命令）"""
    return AgentEvent(
        type="approval",
        data={"decision_id": decision_id, "tool_name": tool_name, "command": command, "cwd": cwd},
        request_id=request_id,
    )


def todo_event(todos: list, request_id: str = "", sender: str = "") -> AgentEvent:
    """T36（2026-12-04）任务清单事件：CC TodoWrite 每次携带完整新清单，
    前端整组替换渲染任务清单卡（web/手机同渲染）。sender = 归属 Agent
    （claude 桥接；形状按 dsh 桥接可复用设计——dsh 适配层归一化后同构发射）。
    todos 元素：{"content", "status"(pending|in_progress|completed), "activeForm"}"""
    data = {"todos": list(todos)}
    if sender:
        data["sender"] = sender
    return AgentEvent(type="todo", data=data, request_id=request_id)


def question_event(question: str, request_id: str = "", sender: str = "") -> AgentEvent:
    """T36（2026-12-04）提问事件：本机终端 Agent 需要用户提供信息/拍板时，
    前端渲染问题卡，用户回复经 resume 续聊带回答案。sender 语义同 todo_event。"""
    data = {"question": str(question)}
    if sender:
        data["sender"] = sender
    return AgentEvent(type="question", data=data, request_id=request_id)


def activity_event(message: str, detail: str = "", request_id: str = "") -> AgentEvent:
    """Agent 当前活动状态（实时显示在管理面板）"""
    return AgentEvent(type="activity", data={"message": message, "detail": detail}, request_id=request_id)


def cwd_event(cwd: str, request_id: str = "", is_git: bool = False,
              branch: str = "", sender: str = "") -> AgentEvent:
    """T37 C1（2026-12-04）：CC 工作目录事件——bridge 每轮会话开始上报当前
    PROJECT_ROOT（是否 git 仓库 + 分支），前端 CC 窗口 cwd 条显示。
    sender 语义同 todo_event（claude 桥接）。"""
    data = {"cwd": str(cwd), "is_git": bool(is_git), "branch": str(branch)}
    if sender:
        data["sender"] = sender
    return AgentEvent(type="cwd", data=data, request_id=request_id)


def vault_sync_event(data: dict, request_id: str = "") -> AgentEvent:
    """vault 同步状态（Obsidian ↔ 知识星球；云端存 _agent_info 供前端徽标轮询）"""
    return AgentEvent(type="vault_sync", data=data, request_id=request_id)


def agent_hello(agent_name: str, capabilities: List[str]) -> AgentEvent:
    """Agent 首次连接时的注册消息"""
    return AgentEvent(
        type="hello",
        data={"agent_name": agent_name, "capabilities": capabilities},
    )


def pong() -> AgentEvent:
    return AgentEvent(type="pong", data="")


# ═══════════════════════════════════════════════════════════════
# SSE: 云端 → 前端（与现有格式兼容）
# ═══════════════════════════════════════════════════════════════

def sse_event(event: AgentEvent) -> Dict[str, Any]:
    """把 AgentEvent 转为 SSE 响应 dict"""
    return {"type": event.type, "data": event.data}
