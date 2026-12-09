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
    """只有「怎么」没有产品词=不注入（防误注入其他主题的怎么类问题）；
    T57（2026-12-09）窄化：产品词+wants 里的「怎么/如何/一步」宽泛词也
    不再触发——「小元怎么用」这类闲聊不得灌进安装段"""
    assert cr._install_guide_snippet("怎么减肥") == ""
    assert cr._install_guide_snippet("claude code 写代码") == ""
    assert cr._install_guide_snippet("小元怎么用") == ""
    assert cr._install_guide_snippet("如何和小元AI聊天") == ""


def test_injection_has_declaration_prefix():
    out = cr._install_guide_injection("怎么安装本地终端？")
    assert "以它为准完整呈现安装步骤" in out
    assert "一步安装" in out
    assert cr._install_guide_injection("写代码") == ""


def test_injection_bound_user_no_install_steps(monkeypatch):
    """T57（2026-12-09）：已绑定设备（已安装）→ 注入已装提示，不推安装步骤
    （用户拍板「检测用户有没有本地，不要用户有了还给他安装包」）"""
    import api.v1.agent.router as ar
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "17")
    out = cr._install_guide_injection("怎么安装本地终端？", user_id=1)
    assert "已安装" in out
    assert "一步安装" not in out


def test_injection_unbound_user_gets_install_steps(monkeypatch):
    """未绑定设备（没装）→ 照常注入官方安装步骤"""
    import api.v1.agent.router as ar
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: None)
    out = cr._install_guide_injection("怎么安装本地终端？", user_id=1)
    assert "一步安装" in out


def test_local_install_note_branches(monkeypatch):
    """T57：_local_install_note 已装→引导启动 / 未装→按需一句话引导"""
    import api.v1.agent.router as ar
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: "17")
    bound = cr._local_install_note(1)
    assert "启动电脑上的小元AI Agent" in bound
    assert "官网下载" not in bound  # 已装分支不给下载入口
    monkeypatch.setattr(ar, "_get_bound_agent_id", lambda uid: None)
    unbound = cr._local_install_note(1)
    assert "尚未安装" in unbound
    assert "官网下载" in unbound
    assert cr._local_install_note(None) == ""


def test_missing_guide_file_fails_silent(monkeypatch, tmp_path):
    """文档文件缺失→返回空串，绝不抛异常拖垮对话流"""
    monkeypatch.setattr(cr, "_TERMINAL_GUIDE_PATH", str(tmp_path / "没有.md"))
    cr._GUIDE_CACHE["sig"] = None   # 复位 mtime 缓存
    assert cr._install_guide_snippet("怎么安装本地终端") == ""
    assert cr._install_guide_injection("怎么安装本地终端") == ""
