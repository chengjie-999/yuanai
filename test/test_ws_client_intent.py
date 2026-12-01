"""T30 P2-10 C4 ws_client 能力协商与决策透传测试（2026-12-01）

覆盖：hello payload features 独立键（默认空 / 声明 cloud_intent_v1 /
不污染 capabilities）；_handle_chat_request intent_decision 透传（有值 /
旧 payload 无字段 → None）。
"""
import asyncio

from agent.ws_client import AgentWSClient
from yuanai_core.pure.intent_router import AGENT_FEATURE_CLOUD_INTENT


def _client(features=None):
    kw = {}
    if features is not None:
        kw["features"] = features
    return AgentWSClient(server_url="ws://localhost:1", agent_id="a1",
                         agent_name="测试", capabilities=["script_analysis"],
                         **kw)


def test_hello_payload_default_empty_features():
    """旧构造路径（不传 features）→ hello 带空 features 键，capabilities 不污染"""
    p = _client()._hello_payload()
    assert p["type"] == "hello"
    assert p["data"]["features"] == []
    assert p["data"]["capabilities"] == ["script_analysis"]


def test_hello_payload_declares_cloud_intent():
    p = _client(features=[AGENT_FEATURE_CLOUD_INTENT])._hello_payload()
    assert p["data"]["features"] == [AGENT_FEATURE_CLOUD_INTENT]
    # features 是独立键，不进 capabilities（前端能力标签不污染）
    assert p["data"]["capabilities"] == ["script_analysis"]
    assert AGENT_FEATURE_CLOUD_INTENT not in p["data"]["capabilities"]


def test_handle_chat_request_passes_intent_decision():
    decision = {"v": 1, "rules_version": 1, "intent": "data_task",
                "confidence": 0.8, "source": "rule", "fallback": "not_needed"}
    c = _client()
    c._ws = None  # _send 静默跳过，不依赖真实连接
    captured = {}

    async def handler(req):
        captured["req"] = req
        if False:  # 生成器形态占位
            yield None

    c.on_chat_request(handler)
    asyncio.run(c._handle_chat_request({
        "request_id": "r1", "session_id": "s1", "user_id": 1,
        "messages": [], "intent_decision": decision,
    }))
    assert captured["req"].intent_decision == decision


def test_handle_chat_request_old_payload_intent_none():
    """旧云端 payload 无 intent_decision 键 → 字段 None（本地 legacy 分类）"""
    c = _client()
    c._ws = None
    captured = {}

    async def handler(req):
        captured["req"] = req
        if False:
            yield None

    c.on_chat_request(handler)
    asyncio.run(c._handle_chat_request({
        "request_id": "r1", "session_id": "s1", "user_id": 1, "messages": [],
    }))
    assert captured["req"].intent_decision is None
