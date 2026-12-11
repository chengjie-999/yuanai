# -*- coding: utf-8 -*-
"""T62 阶段 0（2026-12-10）LLM key 池接口预留测试：get_provider_keys 数据源
（env 逗号池 + 存储单 key 去重保序）+ KeyRotator 接口（单 key 直通，行为
与阶段 0 现状一致——get_llm 用首 key 不变）。"""
import pytest

from yuanai_core.core import lc


def test_get_provider_keys_env_pool(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEYS", "sk-a , sk-b,sk-a,")
    monkeypatch.setattr(lc, "_get_stored_key", lambda p: None)
    assert lc.get_provider_keys("DeepSeek") == ["sk-a", "sk-b"]


def test_get_provider_keys_env_plus_stored_dedup(monkeypatch):
    monkeypatch.setenv("DOUBAO_API_KEYS", "k1,k2")
    monkeypatch.setattr(lc, "_get_stored_key", lambda p: "k1")
    assert lc.get_provider_keys("Doubao") == ["k1", "k2"]


def test_get_provider_keys_stored_only(monkeypatch):
    monkeypatch.delenv("CUSTOM_API_KEYS", raising=False)
    monkeypatch.setattr(lc, "_get_stored_key", lambda p: "ck" if p == "Custom" else None)
    assert lc.get_provider_keys("Custom") == ["ck"]


def test_rotator_pick_first_key(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEYS", "a,b,c")
    monkeypatch.setattr(lc, "_get_stored_key", lambda p: None)
    r = lc.KeyRotator("DeepSeek")
    assert r.pick() == "a"


def test_rotator_no_keys_returns_none(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEYS", raising=False)
    monkeypatch.setattr(lc, "_get_stored_key", lambda p: None)
    assert lc.KeyRotator("DeepSeek").pick() is None


def test_rotator_mark_failed_noop_placeholder(monkeypatch):
    """阶段 2 才启用冷却摘除；阶段 0 mark_failed 不改变 pick 结果"""
    monkeypatch.setenv("DEEPSEEK_API_KEYS", "a,b")
    monkeypatch.setattr(lc, "_get_stored_key", lambda p: None)
    r = lc.KeyRotator("DeepSeek")
    r.mark_failed("a", cooldown=0)
    assert r.pick() == "a"
