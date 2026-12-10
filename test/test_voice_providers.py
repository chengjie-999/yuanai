# -*- coding: utf-8 -*-
"""T60 语音双源测试（2026-12-10 用户立项「在 DeepSeek 语音基础上把豆包语音
再加上」）：音色注册表纯函数 + /voice/tts 分流路由 + /voice/preview 权限/校验。

分流路由用 monkeypatch urlopen 断言请求目标（DeepSeek / 豆包 openspeech），
不触真实网络；豆包凭据缺失回退 DeepSeek tide 一并覆盖。
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import urllib.request

from yuanai_core.pure.voice_providers import (
    parse_speaker, is_valid_speaker, voice_options, voice_label,
    DEFAULT_VOICES,
)


# ==================== 纯函数：parse_speaker / is_valid_speaker ====================

def test_parse_speaker_prefixed():
    assert parse_speaker("deepseek:tide") == ("deepseek", "tide")
    assert parse_speaker("volcano:zh_female_xiaohe_uranus_bigtts") == \
        ("volcano", "zh_female_xiaohe_uranus_bigtts")


def test_parse_speaker_bare_auto_detect():
    assert parse_speaker("stella") == ("deepseek", "stella")
    assert parse_speaker("tide") == ("deepseek", "tide")
    # 存量 models.json 裸豆包名自愈（2026-09-11 e4a1b69 配置口径）
    assert parse_speaker("zh_male_shaonianzixin_uranus_bigtts") == \
        ("volcano", "zh_male_shaonianzixin_uranus_bigtts")


def test_parse_speaker_unknown_fallback():
    assert parse_speaker("", default_provider="deepseek") == ("deepseek", "tide")
    assert parse_speaker("mars") == ("deepseek", "tide")
    assert parse_speaker("mars", default_provider="volcano") == \
        ("volcano", DEFAULT_VOICES["volcano"])
    # 非法前缀 → 按裸名继续识别；前缀合法但值不在注册表 → 同样收敛
    assert parse_speaker("xx:tide") == ("deepseek", "tide")
    assert parse_speaker("volcano:not_exist") == ("deepseek", "tide")


def test_is_valid_speaker_strict():
    assert is_valid_speaker("tide") and is_valid_speaker("stella")
    assert is_valid_speaker("deepseek:tide")
    assert is_valid_speaker("volcano:zh_female_qingxinnvsheng_uranus_bigtts")
    assert not is_valid_speaker("mars")
    assert not is_valid_speaker("volcano:mars")
    assert not is_valid_speaker("deepseek:mars")
    assert not is_valid_speaker("")


def test_voice_options_single_source():
    """options 是前端音色卡单一事实源：14 档 = DeepSeek 2 + 豆包 12"""
    opts = voice_options()
    assert len(opts) == 14
    assert {o["provider"] for o in opts} == {"deepseek", "volcano"}
    assert all(o["label"] for o in opts)
    ds = [o for o in opts if o["provider"] == "deepseek"]
    assert [o["value"] for o in ds] == ["stella", "tide"]


def test_voice_label():
    assert voice_label("tide") == "tide（男声）"
    assert voice_label("unknown_x") == "unknown_x"


def test_default_agent_voice_map_differentiated():
    """D2 per-agent 固定差异化（2026-09-11 e4a1b69 口径恢复）：6 角色全部
    落在注册表内、音色互不相同（本机小元与统筹小元同音=同一个人）"""
    from config.settings import _DEFAULT_AGENT_VOICE_MAP
    assert set(_DEFAULT_AGENT_VOICE_MAP) == {
        "orchestrator", "local", "analysis", "collection", "automation", "claude"}
    values = list(_DEFAULT_AGENT_VOICE_MAP.values())
    assert len(set(values)) == 5  # orchestrator 与 local 同音
    assert all(is_valid_speaker(v) for v in values)


# ==================== /voice/tts 分流路由（mock urlopen，不触网） ====================

class _FakeResp:
    """空响应：流循环立即结束 → 仅 pack_end 帧，无音频也无不稳定断言"""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return b""


def _capture_urlopen(monkeypatch):
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return captured


@pytest.fixture
def db():
    try:
        from db.session import get_db
        return get_db()
    except Exception:
        pytest.skip("MySQL 不可用")


@pytest.fixture
def admin_headers(db):
    """自建 admin 测试账号 → JWT headers（/voice/preview 用）"""
    from db.session import User
    from api.v1.auth.utils import create_token
    r = db.register_user("__voice_admin__", "test1234", role="admin")
    if "error" in r:
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__voice_admin__").first().id
    else:
        uid = r["id"]
    token = create_token(uid, "admin", "__voice_admin__")
    return {"Authorization": f"Bearer {token}"}


def test_tts_deepseek_routing(client, auth_headers, monkeypatch):
    """sender 查表命中 deepseek:stella → DeepSeek 端点，voice_id 原样透传"""
    import config.settings as s
    monkeypatch.setattr(s, "AGENT_VOICE_MAP", {"analysis": "deepseek:stella"})
    captured = _capture_urlopen(monkeypatch)
    r = client.post("/api/v1/voice/tts", headers=auth_headers,
                    json={"text": "你好", "sender": "analysis"})
    assert r.status_code == 200
    assert "deepseek.com" in captured["url"]
    assert captured["body"]["voice_id"] == "stella"


def test_tts_volcano_routing(client, auth_headers, monkeypatch):
    """sender 查表命中 volcano:zh_*（凭据在）→ 豆包 openspeech，speaker 裸名透传"""
    import config.settings as s
    monkeypatch.setattr(s, "AGENT_VOICE_MAP",
                        {"automation": "volcano:zh_female_qingxinnvsheng_uranus_bigtts"})
    monkeypatch.setattr(s, "VOICE_TTS_APP_ID", "fake-app")
    monkeypatch.setattr(s, "VOICE_TTS_ACCESS_TOKEN", "fake-token")
    captured = _capture_urlopen(monkeypatch)
    r = client.post("/api/v1/voice/tts", headers=auth_headers,
                    json={"text": "你好", "sender": "automation"})
    assert r.status_code == 200
    assert "openspeech.bytedance.com" in captured["url"]
    assert captured["body"]["req_params"]["speaker"] == "zh_female_qingxinnvsheng_uranus_bigtts"


def test_tts_volcano_creds_missing_falls_back_deepseek(client, auth_headers, monkeypatch):
    """volcano 音色但凭据缺失 → 回退 DeepSeek tide（不再全员静默收敛事故）"""
    import config.settings as s
    monkeypatch.setattr(s, "AGENT_VOICE_MAP",
                        {"orchestrator": "volcano:zh_male_shaonianzixin_uranus_bigtts"})
    monkeypatch.setattr(s, "VOICE_TTS_APP_ID", "")
    monkeypatch.setattr(s, "VOICE_TTS_ACCESS_TOKEN", "")
    captured = _capture_urlopen(monkeypatch)
    r = client.post("/api/v1/voice/tts", headers=auth_headers,
                    json={"text": "你好", "sender": "orchestrator"})
    assert r.status_code == 200
    assert "deepseek.com" in captured["url"]
    assert captured["body"]["voice_id"] == "tide"


def test_tts_text_too_long_400(client, auth_headers, monkeypatch):
    import config.settings as s
    monkeypatch.setattr(s, "VOICE_TTS_MAX_CHARS", 5)
    r = client.post("/api/v1/voice/tts", headers=auth_headers,
                    json={"text": "一二三四五六"})
    assert r.status_code == 400


# ==================== /voice/preview（管理端试听，T60 C1） ====================

def test_preview_requires_admin(client, auth_headers):
    r = client.post("/api/v1/voice/preview", headers=auth_headers,
                    json={"speaker": "tide", "text": "你好"})
    assert r.status_code == 403


def test_preview_invalid_speaker_400(client, admin_headers):
    """管理员 + 注册表外音色 → 400（校验在合成前，不触网）"""
    r = client.post("/api/v1/voice/preview", headers=admin_headers,
                    json={"speaker": "mars", "text": "你好"})
    assert r.status_code == 400
    assert "音色" in r.json()["detail"]


def test_preview_admin_valid_speaker_shares_tts_chain(client, admin_headers, monkeypatch):
    """admin + 合法豆包音色 → 与 /tts 同一合成链（mock 断言落到豆包端点）"""
    import config.settings as s
    monkeypatch.setattr(s, "VOICE_TTS_APP_ID", "fake-app")
    monkeypatch.setattr(s, "VOICE_TTS_ACCESS_TOKEN", "fake-token")
    captured = _capture_urlopen(monkeypatch)
    r = client.post("/api/v1/voice/preview", headers=admin_headers,
                    json={"speaker": "volcano:zh_male_wenrouxiaoge_uranus_bigtts",
                          "text": "你好，我是小元"})
    assert r.status_code == 200
    assert "openspeech.bytedance.com" in captured["url"]
    assert captured["body"]["req_params"]["speaker"] == "zh_male_wenrouxiaoge_uranus_bigtts"
