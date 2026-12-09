# -*- coding: utf-8 -*-
"""T56 桥接 cwd 解析单测（2026-12-09）：agent/claude_bridge._cwd_for

C4 核心：请求带 project_name → 解析到项目文件夹（ensure_project 幂等）；
无项目名 → 回落全局目录（源码模式=仓库根）；非法名 → 本机拦截回落，
绝不 spawn 到仓库外。零网络零 DB——CC_PROJECTS_ROOT/frozen_data_root
monkeypatch 到 tmp_path。
"""
import os
import shutil
from types import SimpleNamespace

import pytest

from utils.data_path import root_path


@pytest.fixture()
def isolated(monkeypatch, tmp_path):
    proj_root = str(tmp_path / "projects_root")
    os.makedirs(proj_root, exist_ok=True)
    monkeypatch.setenv("CC_PROJECTS_ROOT", proj_root)
    monkeypatch.delenv("CC_PROJECT_DIR", raising=False)
    monkeypatch.setattr("utils.data_path.frozen_data_root",
                        lambda: str(tmp_path / "data_root"))
    return {"proj_root": proj_root}


def test_cwd_for_without_project_falls_back_to_global(isolated):
    from agent.claude_bridge import _cwd_for
    cwd = _cwd_for(SimpleNamespace(project_name=""))
    assert os.path.normcase(cwd) == os.path.normcase(root_path())


def test_cwd_for_with_project_initializes_folder(isolated):
    from agent.claude_bridge import _cwd_for
    cwd = _cwd_for(SimpleNamespace(project_name="桥接项目"))
    assert cwd == os.path.join(isolated["proj_root"], "桥接项目")
    assert os.path.isdir(cwd)
    # 项目 CLAUDE.md 就绪（CC spawn 后自动加载项目上下文）
    assert os.path.isfile(os.path.join(cwd, "CLAUDE.md"))


def test_cwd_for_project_idempotent_same_path(isolated):
    from agent.claude_bridge import _cwd_for
    req = SimpleNamespace(project_name="桥接幂等")
    assert _cwd_for(req) == _cwd_for(req)


def test_cwd_for_evil_name_rejected_falls_back(isolated):
    from agent.claude_bridge import _cwd_for
    cwd = _cwd_for(SimpleNamespace(project_name="../evil"))
    assert os.path.normcase(cwd) == os.path.normcase(root_path())
    assert not os.path.exists(os.path.join(isolated["proj_root"], "evil"))


def test_cwd_snapshot_with_request_resolves_project(isolated):
    from agent.claude_bridge import _cwd_snapshot
    snap = _cwd_snapshot(SimpleNamespace(project_name="快照项目"))
    assert os.path.normcase(snap["cwd"]) == os.path.normcase(
        os.path.join(isolated["proj_root"], "快照项目"))
    if shutil.which("git"):
        assert snap["is_git"] is True   # ensure_project 已 git init


def test_cwd_snapshot_without_request_global(isolated):
    from agent.claude_bridge import _cwd_snapshot
    snap = _cwd_snapshot(None)
    assert os.path.normcase(snap["cwd"]) == os.path.normcase(root_path())
