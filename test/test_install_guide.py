# -*- coding: utf-8 -*-
"""T56 C6 安装说明书注入单测（2026-12-09）：chat/router 的
_install_guide_snippet/_install_guide_injection——关键词 AND 匹配 + 锚点截段
（单事实源=docs/terminal-guide.md，改文档即改注入）。零网络零 DB。
"""
import api.v1.chat.router as cr


def test_hit_install_question_returns_full_snippet():
    text = cr._install_guide_snippet("怎么安装本地终端？Claude Code 环境怎么配置")
    assert "## 1. 一步安装" in text or "一步安装" in text
    # 说明书关键事实：DeepSeek key 唯一不可省略 + 官方链接 + 一键补全路径
    assert "DeepSeek" in text
    assert "api-docs.deepseek.com" in text
    assert "打开终端" in text


def test_hit_variants():
    for q in ("小元的claude code怎么配置", "cc 终端安装教程", "如何安装本地 agent",
              "yuan 环境配置一步完成"):
        assert cr._install_guide_snippet(q), q


def test_miss_unrelated_prompt_returns_empty():
    for q in ("写一个排序算法", "今天天气怎么样", "分析这份数据"):
        assert cr._install_guide_snippet(q) == ""


def test_wants_only_not_enough():
    """只有「怎么」没有产品词=不注入（防误注入其他主题的怎么类问题）"""
    assert cr._install_guide_snippet("怎么减肥") == ""
    assert cr._install_guide_snippet("claude code 写代码") == ""


def test_injection_has_declaration_prefix():
    out = cr._install_guide_injection("怎么安装本地终端？")
    assert "以它为准完整呈现安装步骤" in out
    assert "一步安装" in out
    assert cr._install_guide_injection("写代码") == ""


def test_missing_guide_file_fails_silent(monkeypatch, tmp_path):
    """文档文件缺失→返回空串，绝不抛异常拖垮对话流"""
    monkeypatch.setattr(cr, "_TERMINAL_GUIDE_PATH", str(tmp_path / "没有.md"))
    cr._GUIDE_CACHE["sig"] = None   # 复位 mtime 缓存
    assert cr._install_guide_snippet("怎么安装本地终端") == ""
    assert cr._install_guide_injection("怎么安装本地终端") == ""
