# -*- coding: utf-8 -*-
"""工作台文件浏览器测试（T26，2026-11-23）：agent/workspace.py 处理器。

覆盖：脱敏（敏感字段打码）/记忆文件白名单/路径穿越拒绝/成品区白名单/
二进制提示/工作目录切换校验（拒绝不存在/盘符根）。
"""
import io
import json
import os

import pytest


@pytest.fixture
def ws_tmp(tmp_path, monkeypatch):
    """data 根重定向 + 造测试文件"""
    from utils import data_path
    d = tmp_path / "data"
    d.mkdir()
    # 记忆文件（含敏感字段）
    (d / "agent_config.json").write_text(
        json.dumps({"skills": ["analysis"], "agent_secret": "SECRET-VALUE"}),
        encoding="utf-8")
    (d / "terminal_sessions.json").write_text("{}", encoding="utf-8")
    # 成品区
    (d / "analysis").mkdir()
    (d / "analysis" / "r1.txt").write_text("分析结果A", encoding="utf-8")
    (d / "downloads").mkdir()
    (d / "logs").mkdir()
    (d / "logs" / "dev.log").write_text("log line", encoding="utf-8")
    # 白名单外的敏感文件（不应可读）
    (d / "agent_identity.json").write_text(json.dumps({"agent_secret": "X"}), encoding="utf-8")
    monkeypatch.setattr(data_path, "root_path", lambda: str(tmp_path))
    return tmp_path


def test_memory_tree_whitelist_and_redact(ws_tmp):
    from agent.workspace import _memory_tree, _read_memory_file
    tree = _memory_tree()
    names = {f["name"] for f in tree}
    assert "agent_config.json" in names
    assert "agent_identity.json" not in names  # 白名单外不出现
    r = _read_memory_file("agent_config.json")
    assert r["ok"] is True
    text = json.dumps(r["content"], ensure_ascii=False)  # 中文断言须 ensure_ascii=False
    assert "SECRET-VALUE" not in text          # 脱敏生效
    assert "已隐藏" in text
    # 白名单外文件拒绝
    assert _read_memory_file("agent_identity.json")["ok"] is False
    assert _read_memory_file("../secret.md")["ok"] is False


def test_artifact_whitelist_and_traversal(ws_tmp):
    from agent.workspace import _read_artifact, _safe_join
    r = _read_artifact("analysis/r1.txt")
    assert r["ok"] is True and "分析结果A" in r["content"]
    # 穿越：白名单外目录 / 相对路径
    assert _read_artifact("../agent_identity.json")["ok"] is False
    assert _read_artifact("analysis/../../agent_identity.json")["ok"] is False
    # _safe_join 直接校验
    root = str(ws_tmp / "data")
    assert _safe_join(root, "../x") == ""
    assert _safe_join(root, "analysis/../..") == ""
    assert _safe_join(root, "analysis/r1.txt").endswith("r1.txt")


def test_artifact_binary_hint(ws_tmp):
    from agent.workspace import _read_artifact
    p = ws_tmp / "data" / "analysis" / "img.png"
    p.write_bytes(b"\x89PNG")
    r = _read_artifact("analysis/img.png")
    assert r["ok"] is True and r.get("binary") is True


def test_handle_workspace_request_ops(ws_tmp, monkeypatch):
    from agent import workspace
    r = workspace.handle_workspace_request("info", {})
    assert r["ok"] and "project_dir" in r
    r = workspace.handle_workspace_request("tree", {})
    assert r["ok"] and r["memory"] and r["git"]
    r = workspace.handle_workspace_request("nope", {})
    assert r["ok"] is False


def test_set_dir_validation(ws_tmp, monkeypatch):
    from agent import workspace
    from utils import data_path
    # cc_workspace 用 frozen_data_root（不经过 root_path）——重定向防污染真实配置
    monkeypatch.setattr(data_path, "frozen_data_root", lambda: str(ws_tmp))
    # 不存在目录
    r = workspace._set_project_dir(str(ws_tmp / "nope"))
    assert r["ok"] is False
    # 盘符根/用户主目录拒绝
    assert workspace._set_project_dir(os.path.abspath(os.sep))["ok"] is False
    assert workspace._set_project_dir(os.path.expanduser("~"))["ok"] is False
    # 合法目录 → 成功（cc_config.json 落 tmp 数据根）
    ok_dir = ws_tmp / "proj"
    ok_dir.mkdir()
    r = workspace._set_project_dir(str(ok_dir))
    assert r["ok"] is True
    cfg = ws_tmp / "cc_config.json"  # frozen_data_root 根下（非 data/ 下）
    assert cfg.exists()
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data.get("project_dir")


def test_cloud_endpoint_offline_human(client):
    """Agent 离线 → 503 人话（不 500）"""
    r = client.post("/api/v1/agent/workspace/call", json={"op": "info"})
    assert r.status_code in (401, 503)  # 未登录 401；登录后离线 503
    if r.status_code == 503:
        assert "不在线" in r.json()["detail"]


if __name__ == "__main__":
    print("测试入口：pytest test/test_workspace.py -v")
