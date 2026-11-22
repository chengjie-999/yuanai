# -*- coding: utf-8 -*-
"""委派生命周期统一治理测试（T25 缺口③，2026-11-22）

DelegationRegistry：登记/取消/清理/幂等；口径常量收敛（心跳/预算/截断）；
Orchestrator.cancel_request 统一入口（脚本 + 委派回调双段触发）。
"""
import pytest

from agent.delegation import (
    DelegationRegistry, DELEGATIONS,
    DELEGATE_HEARTBEAT_S, DELEGATE_MAX_BUDGET_USD, DELEGATE_OUTPUT_CAP,
)


def test_registry_register_and_cancel():
    reg = DelegationRegistry()
    killed = []
    reg.register("req-1", lambda: killed.append("a"))
    reg.register("req-1", lambda: killed.append("b"))
    reg.register("req-2", lambda: killed.append("c"))
    assert reg.active() == 2
    assert reg.cancel("req-1") == 2
    assert killed == ["a", "b"]
    assert reg.active() == 1
    assert reg.cancel("req-1") == 0  # 已取消 → 幂等空转


def test_registry_callback_exception_swallowed():
    reg = DelegationRegistry()
    hits = []

    def boom():
        raise RuntimeError("boom")

    reg.register("r", boom)
    reg.register("r", lambda: hits.append(1))
    assert reg.cancel("r") == 1  # boom 被吞，正常回调计数
    assert hits == [1]


def test_registry_discard_and_empty_rid():
    reg = DelegationRegistry()
    reg.register("r", lambda: None)
    reg.discard("r")
    assert reg.active() == 0
    reg.register("", lambda: None)  # 空 request_id 不登记（无归属不联动）
    assert reg.active() == 0


def test_constants_converged():
    """口径常量：心跳 30s（SSE 300s 超时留余量）/预算 10 USD/截断 8000"""
    assert DELEGATE_HEARTBEAT_S == 30
    assert DELEGATE_MAX_BUDGET_USD == 10
    assert DELEGATE_OUTPUT_CAP == 8000


def test_claude_delegate_uses_shared_constants():
    """claude_delegate 的预算/心跳/截断指向 delegation 单点常量"""
    from agent.tools import claude_delegate as cd
    assert cd.HEARTBEAT_SECONDS == DELEGATE_HEARTBEAT_S
    assert cd.MAX_OUTPUT_CHARS == DELEGATE_OUTPUT_CAP


def test_orchestrator_cancel_both_segments(monkeypatch):
    """统一入口：脚本段 + 委派段双触发（脚本段成功写日志、委派回调执行）"""
    from agent import orchestrator as orch
    logs = []
    calls = []
    monkeypatch.setattr(orch.logger, "info", lambda msg, *a: logs.append((msg, a)))
    monkeypatch.setattr("agent.scripts.registry.cancel_running", lambda rid: 7)
    o = orch.Orchestrator(enabled_skills=[], enable_claude=False)
    DELEGATIONS.register("x", lambda: calls.append("cb"))
    o.cancel_request("x")
    assert any("脚本子进程" in m and 7 in a for m, a in logs)  # 脚本段生效
    assert "cb" in calls  # 委派回调已触发
    # 脚本段异常不阻断委派段（异常走 logger.warning）
    calls2, warns2 = [], []
    monkeypatch.setattr(orch.logger, "warning", lambda msg, *a: warns2.append(msg))
    monkeypatch.setattr("agent.scripts.registry.cancel_running",
                        lambda rid: (_ for _ in ()).throw(RuntimeError("down")))
    DELEGATIONS.register("y", lambda: calls2.append("cb2"))
    o.cancel_request("y")
    assert "cb2" in calls2
    assert any("脚本段失败" in m for m in warns2)


if __name__ == "__main__":
    print("测试入口：pytest test/test_delegation.py -v")
