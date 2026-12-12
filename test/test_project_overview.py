"""T37 C3（2026-12-04）小元简洁风格 + 项目说明书注入测试

覆盖：project-overview.md 存在 + ≤800 汉字 + 必备章节；agent_doc 加载器
可读；简洁硬性风格进 orchestrator/cloud_fallback 两卡；云端三注入点
（/stream 主提示 / /stream 回退 _OFFLINE_SYSTEM_PROMPT / claude-stream 回退）；
T22 白名单端点无鉴权可读。
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.data_path import root_path  # noqa: E402


def _read_doc(name: str) -> str:
    p = os.path.join(root_path(), "docs", "agents", f"{name}.md")
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


def _han_chars(text: str) -> int:
    return sum(1 for c in text if "一" <= c <= "鿿")


def test_overview_exists_and_within_budget():
    """说明书存在 + 正文汉字 ≤800（token 护栏）"""
    doc = _read_doc("project-overview")
    body = "\n".join(l for l in doc.splitlines() if not l.strip().startswith("#"))
    assert _han_chars(body) <= 800
    # 必备章节：项目是什么 / 架构一句话 / 五类能力清单 / 当前开发状态
    for head in ("项目是什么", "架构一句话", "五类能力清单", "用户是谁", "当前开发状态"):
        assert head in doc


def test_agent_doc_loader_reads_overview():
    from yuanai_core.agent_docs import agent_doc
    doc = agent_doc("project-overview")
    assert "小元AI" in doc and "五类能力清单" in doc


def test_concise_style_in_both_cards():
    """简洁硬性风格进两卡工作方式（单一事实源，改文档即改认知）"""
    for name in ("orchestrator", "cloud_fallback"):
        doc = _read_doc(name)
        assert "简洁硬性风格" in doc
        # 2026-12-12 用户实测「文字还是很多」再收紧：先结论后要点 +
        # 默认两三段以内 + 搜索/工具结果不整段复述
        assert "先结论后要点" in doc and "两三段以内" in doc and "不要大段复述" in doc


def test_overview_injected_into_offline_prompt():
    """/stream 回退：_OFFLINE_SYSTEM_PROMPT 模块级已挂说明书"""
    from api.v1.chat import router as cr
    assert cr._OVERVIEW
    assert "五类能力清单" in cr._OVERVIEW
    assert "五类能力清单" in cr._OFFLINE_SYSTEM_PROMPT


def test_overview_served_by_t22_endpoint(client):
    """T22 白名单：project-overview 无鉴权可读（智能体面同步可见）"""
    r = client.get("/api/v1/agents/project-overview.md")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert "五类能力清单" in r.text
