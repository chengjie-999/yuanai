# -*- coding: utf-8 -*-
"""委派生命周期统一治理（T25 缺口③，2026-11-22 立项「全部打通」开工）

三处委派面（分析脚本 registry / CC 委派 claude_delegate / 自动化 automation）
此前各自漂移——心跳间隔、预算、输出截断、停止联动登记各写各的：
- registry：_running_procs dict 按 request_id 登记子进程
- claude_delegate：--max-budget-usd 硬编码 + asyncio 30s 心跳
- automation：threading 10s 时间心跳（注释称「与 registry 同款」实为 10s）

统一口径（改一处三处生效）：
- 心跳 30s（防云端 SSE 300s 超时，30s 留余量——原 10s 反而更频繁无必要）
- CC 预算 10 USD、委派输出截断 8000 字、委派硬超时 30 分钟
- 停止联动：request_id → 取消回调登记表单点
"""
import threading

# ---- 统一口径常量 ----
DELEGATE_HEARTBEAT_S = 30       # 心跳间隔（秒）
DELEGATE_MAX_BUDGET_USD = 10    # CC 委派预算上限（美元）
DELEGATE_OUTPUT_CAP = 8000      # 委派输出回传截断（字符）
DELEGATE_TIMEOUT_S = 1800       # 委派硬超时（秒）


class DelegationRegistry:
    """运行中委派登记表：request_id → 取消回调列表。

    停止联动单点：云端 stop_request 事件 → cancel(request_id) 调用全部
    登记回调（杀脚本子进程 / 取消 asyncio 任务 / 置停止标志）。回调必须
    幂等（可能被多次调用）且不抛异常（内部吞掉）。
    """

    def __init__(self):
        self._entries: dict = {}
        self._lock = threading.Lock()

    def register(self, request_id: str, cancel_fn) -> None:
        """登记取消回调；request_id 为空不登记（无归属的调用不受停止联动）"""
        if not request_id or not callable(cancel_fn):
            return
        with self._lock:
            self._entries.setdefault(request_id, []).append(cancel_fn)

    def cancel(self, request_id: str) -> int:
        """触发该请求的全部取消回调；返回回调数。回调异常逐个吞掉。"""
        if not request_id:
            return 0
        with self._lock:
            fns = list(self._entries.pop(request_id, []))
        cancelled = 0
        for fn in fns:
            try:
                fn()
                cancelled += 1
            except Exception:
                pass
        return cancelled

    def discard(self, request_id: str) -> None:
        """委派正常结束：清理登记（不触发取消）"""
        with self._lock:
            self._entries.pop(request_id, None)

    def active(self) -> int:
        """当前登记中的请求数（观测/调试用）"""
        with self._lock:
            return len(self._entries)


# 模块级单例（与既有 registry._running_procs 的模块级用法同构）
DELEGATIONS = DelegationRegistry()
