# -*- coding: utf-8 -*-
"""娱乐模式（E1）：chat_mode=entertainment 强制云端直连——跳过本地 Agent 桥接、
使用专属娱乐人设提示（非回退提示）、忽略 @定向；工作模式不受影响。"""

import pytest

@pytest.fixture(autouse=True)
def _bypass_quota(monkeypatch):
    """测试绕开每日消息配额（真实会话已把测试账号打满 50 条/天）"""
    try:
        monkeypatch.setattr("api.v1.db_helpers.check_daily_quota", lambda *a, **kw: True)
    except Exception:
        pass



def _fake_cloud_llm(monkeypatch, chat_router, agent_router, forward_fn):
    """公共 mock：截获 system prompt；forward_to_agent 行为由 forward_fn 决定"""
    captured = {}

    def _fake_get_llm(*a, **kw):
        return object()

    async def _fake_stream(llm, messages, tools, **kwargs):
        captured["system"] = messages[0]["content"]
        yield {"type": "done", "data": "e1-ok"}

    monkeypatch.setattr(chat_router, "get_llm", _fake_get_llm)
    monkeypatch.setattr(chat_router, "stream_agent_events", _fake_stream)
    monkeypatch.setattr(agent_router, "forward_to_agent", forward_fn)
    return captured


class TestEntertainmentMode:

    def test_entertainment_skips_bridge_and_uses_persona(self, client, auth_headers, monkeypatch):
        """娱乐模式：不调 forward_to_agent、人设提示含「娱乐」、非回退提示、忽略 @定向"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        from api.v1.agent import router as agent_router
        from api.v1.chat import router as chat_router

        async def _boom(*a, **kw):
            raise AssertionError("娱乐模式不应走本地 Agent 桥接")

        captured = _fake_cloud_llm(monkeypatch, chat_router, agent_router, _boom)

        resp = client.post("/api/v1/chat/stream", json={
            "prompt": "你好，陪我聊聊天",
            "session_id": "e1-test-session",
            "chat_mode": "entertainment",
            # 娱乐模式不委派：即使带了 @定向 也忽略（提示不含角色切换）
            "target_agent": "analysis",
        }, headers=auth_headers)

        assert resp.status_code == 200
        assert "e1-ok" in resp.text
        sys_prompt = captured["system"]
        assert "娱乐" in sys_prompt
        assert "本地智能体离线" not in sys_prompt  # 专属人设 ≠ 云端回退提示
        assert "从此刻起你就是" not in sys_prompt  # @定向身份注入在娱乐模式被忽略

    def test_work_mode_still_bridges(self, client, auth_headers, monkeypatch):
        """工作模式（默认）：仍走桥接分支，离线时用回退提示（对照基准）"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        from api.v1.agent import router as agent_router
        from api.v1.chat import router as chat_router

        called = {}

        async def _fake_forward(*a, **kw):
            called["yes"] = True
            return None  # 无在线 Agent → 云端回退

        captured = _fake_cloud_llm(monkeypatch, chat_router, agent_router, _fake_forward)

        resp = client.post("/api/v1/chat/stream", json={
            "prompt": "你好",
            "session_id": "e1-test-session",
        }, headers=auth_headers)

        assert resp.status_code == 200
        assert called.get("yes") is True  # 工作模式走桥接尝试
        # T57（2026-12-09 用户拍板「云端才是核心」）：回退提示去掉「本地智能体
        # 离线」标注——云端即主身份
        assert "在云端直接为用户服务" in captured["system"]
        assert "本地智能体离线" not in captured["system"]


class TestEntertainmentVoice:
    """E5 语音联动：娱乐模式通话人设（同通道仅换 SystemMessages，不碰 RTC 网络）"""

    def test_voice_persona_switches_by_mode(self, monkeypatch):
        from config import settings
        monkeypatch.setattr(settings, "VOICE_LLM_ENDPOINT_ID", "ep-test-123")
        from api.v1.voice.router import _build_start_body

        ent = _build_start_body("app", "room", "task", "user1", chat_mode="entertainment")
        work = _build_start_body("app", "room", "task", "user1", chat_mode="work")

        # LLMConfig 嵌套在 body["Config"] 下
        ent_msgs = ent["Config"].get("LLMConfig", {}).get("SystemMessages") or []
        work_msgs = work["Config"].get("LLMConfig", {}).get("SystemMessages") or []
        assert ent_msgs and "娱乐" in ent_msgs[0]
        assert work_msgs and "娱乐" not in work_msgs[0] and "语音助手" in work_msgs[0]

    def test_voice_start_accepts_chat_mode(self, client, auth_headers):
        """请求体带 chat_mode 不被 422 拒绝（本地无火山凭据时 503/502 属预期）"""
        if not auth_headers:
            pytest.skip("需要有效登录凭据")
        resp = client.post("/api/v1/voice/start", json={"chat_mode": "entertainment"},
                           headers=auth_headers)
        assert resp.status_code != 422
