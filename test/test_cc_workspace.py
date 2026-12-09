# -*- coding: utf-8 -*-
"""T56 项目工作台机器侧测试（2026-12-09）：agent/cc_workspace.py

ensure_project 幂等（mkdir + guard 三件套 + CLAUDE.md 模板 + git init）、
项目名校验（云边双守本机侧）、switch=set_project_dir 落盘与 resolve 生效、
projects_root 解析链。全部本机零网络零 DB——frozen_data_root monkeypatch
到 tmp_path，绝不污染真实 %LOCALAPPDATA% 配置。
"""
import json
import os
import shutil

import pytest

import agent.cc_workspace as cw
from yuanai_core.pure.project_name import validate_project_name


@pytest.fixture()
def isolated(monkeypatch, tmp_path):
    """隔离数据根与工作台根：配置落 tmp，不动真实 cc_config.json"""
    data_root = str(tmp_path / "data_root")
    proj_root = str(tmp_path / "projects_root")
    os.makedirs(data_root, exist_ok=True)
    os.makedirs(proj_root, exist_ok=True)
    monkeypatch.setattr("utils.data_path.frozen_data_root", lambda: data_root)
    monkeypatch.setenv("CC_PROJECTS_ROOT", proj_root)
    monkeypatch.delenv("CC_PROJECT_DIR", raising=False)
    return {"data_root": data_root, "proj_root": proj_root}


# ===================== 项目名校验（yuanai_core.pure，云边共用） =====================

def test_validate_project_name_ok():
    assert validate_project_name("官网改版") == "官网改版"
    assert validate_project_name("  名字  ") == "名字"
    assert validate_project_name("x" * 64) == "x" * 64


@pytest.mark.parametrize("bad", [
    "", "a/b", "a\\b", "a:b", "a?b", "a*b", "a<b", "con", "CON.txt", "nul",
    "com1", "lpt9", "..", ".", "ends.", "x" * 65, "a\x00b",
])
def test_validate_project_name_rejects(bad):
    with pytest.raises(ValueError):
        validate_project_name(bad)


# ===================== ensure_project =====================

def test_ensure_project_creates_guard_and_template(isolated):
    r = cw.ensure_project("项目甲")
    assert r["ok"] is True and r["created"] is True
    assert r["path"] == os.path.join(isolated["proj_root"], "项目甲")
    # guard 三件套 + 项目模板 + git init
    assert os.path.isfile(os.path.join(r["path"], "scripts", "hooks",
                                       "claude_guard.py"))
    assert os.path.isfile(os.path.join(r["path"], ".claude", "settings.json"))
    readme = os.path.join(r["path"], "CLAUDE.md")
    assert os.path.isfile(readme)
    with open(readme, encoding="utf-8") as f:
        assert "项目甲" in f.read()
    if shutil.which("git"):
        assert os.path.isdir(os.path.join(r["path"], ".git"))


def test_ensure_project_idempotent_never_overwrites(isolated):
    r1 = cw.ensure_project("项目乙")
    readme = os.path.join(r1["path"], "CLAUDE.md")
    with open(readme, "a", encoding="utf-8") as f:
        f.write("\n用户自己写的内容\n")
    r2 = cw.ensure_project("项目乙")
    assert r2["ok"] is True and r2["created"] is False
    assert r2["path"] == r1["path"]
    with open(readme, encoding="utf-8") as f:
        assert "用户自己写的内容" in f.read()


@pytest.mark.parametrize("bad", ["a/b", "../evil", "con", "ends.", "x" * 65])
def test_ensure_project_rejects_bad_name(isolated, bad):
    """本机侧再拦一道（不依赖云端拦截）；不建任何文件夹"""
    r = cw.ensure_project(bad)
    assert r["ok"] is False
    assert r["detail"]
    assert not os.path.exists(os.path.join(isolated["proj_root"], bad))


# ===================== switch / create 请求入口 =====================

def test_handle_switch_writes_config_and_resolves(isolated):
    r = cw.handle_project_request("switch_project", project_id=1, name="项目丙")
    assert r["ok"] is True
    path = r["path"]
    assert os.path.isdir(path)
    # set_project_dir 已落盘 → resolve_project_dir 跟随项目目录
    assert cw.resolve_project_dir() == path
    assert cw.resolve_source() == "config"
    # 配置文件内容对账
    cfg_path = cw.config_file()
    with open(cfg_path, encoding="utf-8") as f:
        assert json.load(f)["project_dir"] == path


def test_handle_create_does_not_write_config(isolated):
    r = cw.handle_project_request("create_project", project_id=1, name="项目丁")
    assert r["ok"] is True and os.path.isdir(r["path"])
    assert cw.get_configured_dir() == ""   # 只建文件夹，不切换全局 cwd
    assert not os.path.isfile(cw.config_file())  # 配置从未落盘


def test_handle_switch_bad_name_rejected(isolated):
    r = cw.handle_project_request("switch_project", project_id=1, name="a/b")
    assert r["ok"] is False


def test_switch_after_create_idempotent(isolated):
    cw.handle_project_request("create_project", project_id=1, name="项目戊")
    r = cw.handle_project_request("switch_project", project_id=1, name="项目戊")
    assert r["ok"] is True and r["created"] is False


# ===================== projects_root 解析链 =====================

def test_resolve_projects_root_env_precedence(isolated):
    assert cw.resolve_projects_root() == isolated["proj_root"]


def test_resolve_projects_root_env_nonexistent_falls_through(isolated,
                                                             monkeypatch):
    """env 指向不存在的目录=失效回落（不 blind 信任环境变量）"""
    monkeypatch.setenv("CC_PROJECTS_ROOT", str(
        os.path.join(isolated["data_root"], "不存在")))
    assert cw.resolve_projects_root() == os.path.join(
        isolated["data_root"], "projects")


def test_resolve_projects_root_default(isolated, monkeypatch):
    monkeypatch.delenv("CC_PROJECTS_ROOT")
    assert cw.resolve_projects_root() == os.path.join(
        isolated["data_root"], "projects")
