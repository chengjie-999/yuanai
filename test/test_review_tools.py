# -*- coding: utf-8 -*-
"""审查者模式测试（T25 缺口④，2026-11-22）：review_dashboard 工具。

覆盖：看板键白名单/文件不存在人话/HTML 剥标签截断/LLM 成功解析/非 JSON 兜底/
LLM 异常人话/工具注册与 gate 登记。
"""
import io
import os
import re

import pytest


def _mk_dashboard(tmp_path, monkeypatch, html: str) -> str:
    """造看板缓存文件 + 重定向 root_path；返回 dash_key"""
    from utils import data_path
    ddir = tmp_path / "data" / "analysis" / "dashboards"
    ddir.mkdir(parents=True, exist_ok=True)
    key = "a" * 32
    (ddir / f"{key}.html").write_text(html, encoding="utf-8")
    monkeypatch.setattr(data_path, "root_path", lambda: str(tmp_path))
    return key


def test_review_invalid_or_missing_key(monkeypatch, tmp_path):
    from yuanai_core.tools.review_tools import review_dashboard
    out = review_dashboard.invoke({"dash_key": "not-hex"})
    assert "不可用" in out
    out2 = review_dashboard.invoke({"dash_key": "b" * 32})
    assert "不可用" in out2


def test_review_load_strips_html_and_truncates(monkeypatch, tmp_path):
    from yuanai_core.tools.review_tools import _load_dashboard_text, _MAX_CHARS
    key = _mk_dashboard(tmp_path, monkeypatch,
                        "<html><style>x</style><script>y</script><div>核心数据</div></html>")
    text = _load_dashboard_text(key)
    assert "核心数据" in text and "x" not in text and "y" not in text
    # 截断
    big = _mk_dashboard(tmp_path, monkeypatch, "数" * (_MAX_CHARS + 500))
    assert len(_load_dashboard_text(big)) == _MAX_CHARS


def test_review_llm_success_json(monkeypatch, tmp_path):
    from yuanai_core.tools.review_tools import review_dashboard
    key = _mk_dashboard(tmp_path, monkeypatch, "<div>数据A 数据B</div>")

    def fake_call(messages, model_name="", temperature=0.1, **kw):
        return ('{"verdict": "好", "summary": "结论明确", '
                '"key_findings": ["要点1"], "risks": [], "suggestion": "建议A"}')

    monkeypatch.setattr("yuanai_core.core.lc.call_llm", fake_call)
    out = review_dashboard.invoke({"dash_key": key})
    assert "【审查结论】好" in out and "要点1" in out and "建议A" in out


def test_review_llm_non_json_fallback(monkeypatch, tmp_path):
    from yuanai_core.tools.review_tools import review_dashboard
    key = _mk_dashboard(tmp_path, monkeypatch, "<div>数据</div>")
    monkeypatch.setattr("yuanai_core.core.lc.call_llm",
                        lambda *a, **k: "自由文本结论（模型未按 JSON 返回）")
    out = review_dashboard.invoke({"dash_key": key})
    assert "自由文本结论" in out


def test_review_llm_error_human(monkeypatch, tmp_path):
    from yuanai_core.tools.review_tools import review_dashboard
    key = _mk_dashboard(tmp_path, monkeypatch, "<div>数据</div>")

    def boom(*a, **k):
        raise RuntimeError("api down")

    monkeypatch.setattr("yuanai_core.core.lc.call_llm", boom)
    out = review_dashboard.invoke({"dash_key": key})
    assert "审查暂不可用" in out


def test_review_registered_and_gated():
    """工具注册（all_tools 含 review_dashboard）+ gate L0 登记（只读）"""
    from yuanai_core.tools import all_tools
    from yuanai_core.pure.tool_gate import gate
    names = {t.name for t in all_tools}
    assert "review_dashboard" in names
    r = gate("review_dashboard")
    assert r.get("level") == "L0" or r.get("allowed") is True  # 只读直执行


if __name__ == "__main__":
    print("测试入口：pytest test/test_review_tools.py -v")
