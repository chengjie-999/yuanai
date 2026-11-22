"""自动化子 Agent：浏览器控制 + 题目审核 + 截图监控。
配置从 skills/automation/skill.yaml 加载。工具按意图组动态加载，节省 ~55% token。"""

import logging
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.prebuilt import create_react_agent

from yuanai_core.core.lc import get_llm
from agent.tools import automation_tools, classify_automation_intent, load_automation_tools_for_intent
from agent.agents.base import AgentBase

logger = logging.getLogger(__name__)


class AutomationAgent(AgentBase):
    """支持两种初始化方式：
    1. AutomationAgent() — 从 skills/automation/skill.yaml 自动加载（推荐）
    2. AutomationAgent(skill_config) — 从传入的 SkillConfig 加载（Orchestrator 使用）"""

    def __init__(self, skill_config=None):
        super().__init__()
        if skill_config is not None:
            self.name = skill_config.name
            self.model_name = skill_config.model
            self._system_prompt = skill_config.system_prompt
        else:
            from skills import skill_registry
            cfg = skill_registry.get("automation")
            if cfg:
                self.name = cfg.name
                self.model_name = cfg.model
                self._system_prompt = cfg.system_prompt
            else:
                self.name = "automation"
                self.model_name = "doubao-seed-2-0-pro"
                self._system_prompt = ""
        # 能力边界身份卡（docs/agents/automation.md，单一事实源，随包分发）
        from yuanai_core.agent_docs import agent_doc
        _doc = agent_doc("automation")
        if _doc:
            self._system_prompt = f"{self._system_prompt}\n\n{_doc}"
        self._tools = None

    @property
    def tools(self):
        if self._tools is None:
            self._tools = automation_tools
        return self._tools

    def run(self, prompt: str, progress_cb=None, request_id: str = "") -> str:
        """react 循环执行（T25 ③ 挂账点 2026-11-22 可取消化）：invoke 在后台
        线程跑，主线程 0.5s 粒度等待——停止生成联动（DELEGATIONS cancel）置
        取消标志 → 立即返回「已停止生成」（底层 invoke 后台自然跑完回收，
        langgraph 同步 invoke 无法硬中断，不假装能杀线程）。
        P2 进度卡：10s 时间心跳（进度条粒度，与 SSE 30s 心跳语义不同）。"""
        import threading

        heartbeat_done = threading.Event()
        cancel_event = threading.Event()
        if request_id:
            from agent.delegation import DELEGATIONS
            DELEGATIONS.register(request_id, cancel_event.set)

        def _heartbeat():
            elapsed = 0
            while not heartbeat_done.wait(10):
                elapsed += 10
                if progress_cb:
                    try:
                        progress_cb(0, 0, f"自动化执行中（已运行 {elapsed} 秒）...")
                    except Exception:
                        pass

        hb = threading.Thread(target=_heartbeat, daemon=True)
        hb.start()
        holder = {}

        def _worker():
            try:
                groups = classify_automation_intent(prompt)
                filtered_tools = load_automation_tools_for_intent(groups)
                logger.info("自动化 Agent 加载 %d 个工具 (组: %s)", len(filtered_tools), groups)
                llm = get_llm(self.model_name, temperature=0.3, verbose=False)
                agent = create_react_agent(llm, filtered_tools)
                messages = [
                    SystemMessage(content=self._system_prompt),
                    HumanMessage(content=prompt),
                ]
                result = agent.invoke({"messages": messages})
                holder["out"] = result["messages"][-1].content
            except Exception as e:
                logger.error("自动化 Agent 异常: %s", e)
                holder["out"] = f"自动化操作失败: {e}"
            finally:
                heartbeat_done.set()

        worker = threading.Thread(target=_worker, daemon=True)
        worker.start()
        while worker.is_alive():
            if cancel_event.is_set():
                heartbeat_done.set()
                if request_id:
                    from agent.delegation import DELEGATIONS
                    DELEGATIONS.discard(request_id)
                return "__ERROR__:已停止生成"
            worker.join(timeout=0.5)
        heartbeat_done.set()
        if request_id:
            from agent.delegation import DELEGATIONS
            DELEGATIONS.discard(request_id)
        return holder.get("out", "自动化操作无输出")
