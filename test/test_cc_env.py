# -*- coding: utf-8 -*-
"""CC 环境自部署逻辑测试（T35 P0）——纯逻辑零网络：命令/网络/安装全部打桩

运行：pytest test/test_cc_env.py -v
"""
import json
import os
import sys
import urllib.error

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))  # noqa: E402
sys.stdout.reconfigure(encoding='utf-8')

from agent import cc_env  # noqa: E402


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b"{}"


def _env_snapshot():
    """快照 ENV_NAMES 原值（开发机真实配置了 ANTHROPIC_*——pop 清理会把它
    永久删掉，泄漏给后续测试（曾致 test_terminal C9 出境开关误拒直连））"""
    return {name: os.environ.get(name) for name in cc_env.ENV_NAMES}


def _env_restore(snap):
    for name, val in snap.items():
        if val is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = val


# ==================== 脱敏 / 校验 ====================

def test_mask_text():
    assert cc_env.mask_text("key: sk-abc123def456") == "key: sk-a****"
    assert cc_env.mask_text("无敏感信息") == "无敏感信息"
    # 只留前 4 位，全 token 不出现
    out = cc_env.mask_text("sk-" + "x" * 60)
    assert out == "sk-x****"


def test_model_re():
    assert cc_env.MODEL_RE.match("deepseek-v4-pro[1m]")
    assert cc_env.MODEL_RE.match("deepseek-v4-flash")
    assert not cc_env.MODEL_RE.match("a;rm -rf /")
    assert not cc_env.MODEL_RE.match("a b")
    assert not cc_env.MODEL_RE.match("")


def test_quote_join_args():
    out = cc_env._join_args(["npm", "install", "-g", r"C:\Program Files\小元\a b.cmd"])
    assert '"C:\\Program Files\\小元\\a b.cmd"' in out
    assert cc_env._join_args(["node", "--version"]) == "node --version"


# ==================== 检测层 ====================

def test_check_node_versions(monkeypatch):
    monkeypatch.setattr(cc_env, "find_node", lambda: "C:/node/node.exe")

    def run(args, timeout=60, cwd=None):
        return 0, "v22.16.0", ""

    monkeypatch.setattr(cc_env, "_run", run)
    assert cc_env.check_node() == (True, "v22.16.0")


def test_check_node_too_old(monkeypatch):
    monkeypatch.setattr(cc_env, "find_node", lambda: "C:/node/node.exe")
    monkeypatch.setattr(cc_env, "_run",
                        lambda *a, **k: (0, "v16.9.0", ""))
    ok, txt = cc_env.check_node()
    assert ok is False and "16" in txt


def test_check_node_missing(monkeypatch):
    monkeypatch.setattr(cc_env, "find_node", lambda: "")
    assert cc_env.check_node() == (False, "未安装")


def test_check_git_parse(monkeypatch):
    monkeypatch.setattr(cc_env, "find_git", lambda: "C:/Git/cmd/git.exe")
    monkeypatch.setattr(cc_env, "_run",
                        lambda *a, **k: (0, "git version 2.47.0.windows.1", ""))
    assert cc_env.check_git() == (True, "2.47.0")


def test_check_mcp_registered(monkeypatch):
    monkeypatch.setattr(cc_env, "find_claude", lambda: "C:/npm/claude.cmd")
    out = ("Checking MCP server health...\n"
           "xiaoyuan: C:\\XiaoYuanAI\\小元AI Agent.exe --run-mcp - ✓ Connected\n")
    monkeypatch.setattr(cc_env, "_run", lambda *a, **k: (0, out, ""))
    assert cc_env.check_mcp() == (True, "已注册")


def test_check_mcp_not_registered(monkeypatch):
    monkeypatch.setattr(cc_env, "find_claude", lambda: "C:/npm/claude.cmd")
    monkeypatch.setattr(cc_env, "_run",
                        lambda *a, **k: (0, "No MCP servers configured", ""))
    assert cc_env.check_mcp() == (False, "未注册")


def test_check_mcp_no_claude(monkeypatch):
    monkeypatch.setattr(cc_env, "find_claude", lambda: "")
    ok, txt = cc_env.check_mcp()
    assert ok is False and "未安装" in txt


def test_check_key_masked(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "sk-secret-token-123")
    ok, txt = cc_env.check_key()
    assert ok is True
    assert "sk-secret-token-123" not in txt
    assert txt.startswith("sk-s****")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN")
    assert cc_env.check_key() == (False, "未配置")


def test_scan_pending_flags(monkeypatch):
    monkeypatch.setattr(cc_env, "check_node", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "check_git", lambda: (True, "2.47.0"))
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (False, "Claude Code 未安装"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (False, "未配置"))
    r = cc_env.scan()
    assert r["npm"]["pending"] is True and "随 Node" in r["npm"]["text"]
    assert r["mcp"]["pending"] is True


# ==================== 凭证层 ====================

def test_write_env(monkeypatch):
    written = {}
    monkeypatch.setattr(cc_env, "_setx",
                        lambda name, value: written.__setitem__(name, value) or True)
    snap = _env_snapshot()
    try:
        n = cc_env.write_env("sk-my-key-123", main="m1", haiku="h1")
    finally:
        _env_restore(snap)
    assert n == 11
    assert set(written) == set(cc_env.ENV_NAMES)
    assert written["ANTHROPIC_AUTH_TOKEN"] == "sk-my-key-123"
    assert written["ANTHROPIC_MODEL"] == "m1"
    assert written["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "h1"
    assert written["ANTHROPIC_BASE_URL"] == "https://api.deepseek.com/anthropic"


def test_write_env_defaults(monkeypatch):
    written = {}
    monkeypatch.setattr(cc_env, "_setx",
                        lambda name, value: written.__setitem__(name, value) or True)
    snap = _env_snapshot()
    try:
        cc_env.write_env("sk-k")
    finally:
        _env_restore(snap)
    assert written["ANTHROPIC_MODEL"] == cc_env.DEFAULT_MAIN_MODEL
    assert written["CLAUDE_CODE_SUBAGENT_MODEL"] == cc_env.DEFAULT_HAIKU_MODEL


def test_clear_env(monkeypatch):
    snap = _env_snapshot()
    for name in cc_env.ENV_NAMES:
        os.environ[name] = "x"
    fallback = []
    monkeypatch.setattr(cc_env, "_run", lambda *a, **k: (0, "", ""))
    monkeypatch.setattr(cc_env, "_setx", lambda n, v: fallback.append(n) or True)
    try:
        cc_env.clear_env()
        assert all(os.environ.get(n) is None for n in cc_env.ENV_NAMES)
    finally:
        _env_restore(snap)
    assert fallback == []  # reg delete 全成功，不走 setx 兜底


def test_verify_key_ok(monkeypatch):
    monkeypatch.setattr(cc_env.urllib.request, "urlopen",
                        lambda req, timeout=20: _Resp())
    assert cc_env.verify_key("sk-test") == (True, "")


def test_verify_key_401(monkeypatch):
    def raise401(req, timeout=20):
        raise urllib.error.HTTPError("https://api.deepseek.com", 401,
                                     "Unauthorized", {}, None)

    monkeypatch.setattr(cc_env.urllib.request, "urlopen", raise401)
    ok, err = cc_env.verify_key("sk-test")
    assert ok is False and "401" in err
    assert "sk-test" not in err


def test_verify_key_network_error(monkeypatch):
    def raise_net(req, timeout=20):
        raise urllib.error.URLError("timed out")

    monkeypatch.setattr(cc_env.urllib.request, "urlopen", raise_net)
    ok, err = cc_env.verify_key("sk-test")
    assert ok is False and "验证失败" in err


# ==================== 镜像解析（2026-12-03 curl 实测结构） ====================

def test_node_msi_name():
    idx = ("6a37b948ef73ae3f9d9ab6eeb4991b8ae  node-v22.20.0-arm64.msi\n"
           "abc123  node-v22.20.0-x64.msi\n")
    assert cc_env._node_msi_name(idx) == "node-v22.20.0-x64.msi"
    assert cc_env._node_msi_name("") == ""


def test_git_installer_url(monkeypatch):
    dirs = json.dumps([
        {"name": "untagged-abc/", "type": "dir"},
        {"name": "v2.11.1.windows.1/", "type": "dir"},
        {"name": "v2.56.1.windows.2/", "type": "dir"},
        {"name": "v2.56.0.windows.4/", "type": "dir"},
    ])
    files = json.dumps([
        {"name": "Git-2.56.1.2-32-bit.exe"},
        {"name": "Git-2.56.1.2-64-bit.exe"},
    ])
    monkeypatch.setattr(cc_env, "_url_fetch",
                        lambda url: files if "windows.2" in url else dirs)
    url, name = cc_env._git_installer_url()
    assert name == "Git-2.56.1.2-64-bit.exe"
    assert url == cc_env.GIT_BINARY_API + "/v2.56.1.windows.2/Git-2.56.1.2-64-bit.exe"


def test_git_installer_url_no_64bit(monkeypatch):
    dirs = json.dumps([{"name": "v2.56.1.windows.2/", "type": "dir"}])
    files = json.dumps([{"name": "Git-2.56.1.2-32-bit.exe"}])
    monkeypatch.setattr(cc_env, "_url_fetch",
                        lambda url: files if "windows.2" in url else dirs)
    assert cc_env._git_installer_url() == ("", "")


def test_git_installer_url_unreachable(monkeypatch):
    monkeypatch.setattr(cc_env, "_url_fetch", lambda url: None)
    assert cc_env._git_installer_url() == ("", "")


# ==================== PATH 刷新 ====================

def test_refresh_path(monkeypatch):
    if os.name != "nt":
        pytest.skip("Windows 注册表口径")
    orig = os.environ.get("PATH", "")

    def fake_run(args, timeout=60, cwd=None):
        if "HKLM" in " ".join(args):
            return 0, "    Path    REG_SZ    C:\\Windows\\system32", ""
        return 0, "    Path    REG_EXPAND_SZ    %USERPROFILE%\\AppData\\npm", ""

    monkeypatch.setattr(cc_env, "_run", fake_run)
    try:
        cc_env.refresh_path()
        p = os.environ["PATH"]
        assert "AppData\\npm" in p
        assert "C:\\Windows\\system32" in p
    finally:
        os.environ["PATH"] = orig


# ==================== MCP 注册 ====================

def test_mcp_add_parts_source(monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    parts = cc_env._mcp_add_parts()
    assert parts[0] == "--"
    assert parts[-1].endswith("mcp_server.py")


def test_mcp_add_parts_frozen(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    parts = cc_env._mcp_add_parts()
    assert parts == ["--", sys.executable, "--run-mcp"]


def test_register_mcp(monkeypatch):
    captured = {}

    def fake_run(args, timeout=60, cwd=None):
        captured["args"] = args
        captured["cwd"] = cwd
        return 0, "", ""

    monkeypatch.setattr(cc_env, "find_claude", lambda: "C:/npm/claude.cmd")
    monkeypatch.setattr(cc_env, "_run", fake_run)
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    ok, txt = cc_env.register_mcp()
    assert ok is True and txt == "已注册"
    joined = " ".join(captured["args"])
    assert "mcp" in joined and "add" in joined and "xiaoyuan" in joined
    assert captured["cwd"] == os.path.expanduser("~")  # 绕开项目级询问


def test_register_mcp_fail(monkeypatch):
    monkeypatch.setattr(cc_env, "find_claude", lambda: "C:/npm/claude.cmd")
    monkeypatch.setattr(cc_env, "_run",
                        lambda *a, **k: (1, "", "already exists"))
    ok, txt = cc_env.register_mcp()
    assert ok is False and "already exists" in txt


# ==================== 编排层 ====================

def _all_ready(monkeypatch):
    """打桩成全环境就绪（含 key）"""
    monkeypatch.setattr(cc_env, "refresh_path", lambda: None)
    monkeypatch.setattr(cc_env, "check_node", lambda: (True, "v22.16.0"))
    monkeypatch.setattr(cc_env, "check_npm", lambda: (True, "10.9.0"))
    monkeypatch.setattr(cc_env, "check_git", lambda: (True, "2.47.0"))
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "sk-existing-123")
    monkeypatch.setattr(cc_env, "verify_key", lambda key: (True, ""))


def test_deploy_all_ready_skips(monkeypatch):
    _all_ready(monkeypatch)
    steps = []
    ready, summary = cc_env.deploy(on_step=lambda s, t, m: steps.append((s, t, m)))
    assert ready is True and "打开终端" in summary
    assert [s[1] for s in steps if s[0] != "key"] == ["skip"] * 5
    assert steps[-1] == ("key", "ok", "本机已有 Key（sk-e****），验证通过")


def test_deploy_installs_node(monkeypatch):
    _all_ready(monkeypatch)
    monkeypatch.setattr(cc_env, "check_node", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "install_node",
                        lambda on_log=None: (True, "v22.20.0"))
    steps = []
    ready, _ = cc_env.deploy(on_step=lambda s, t, m: steps.append((s, t, m)))
    assert ready is True
    assert ("node", "installed", "Node.js v22.20.0 安装完成") in steps


def test_deploy_node_fail_aborts(monkeypatch):
    _all_ready(monkeypatch)
    monkeypatch.setattr(cc_env, "check_node", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "install_node",
                        lambda on_log=None: (False, "自动安装失败"))
    steps = []
    ready, summary = cc_env.deploy(on_step=lambda s, t, m: steps.append((s, t, m)))
    assert ready is False and "Node.js" in summary
    # info + error 两步都停在 node 层，npm 之后一概没跑
    assert [s[0] for s in steps] == ["node", "node"]
    assert steps[0][1] == "info" and steps[-1][1] == "error"


def test_deploy_git_fail_continues(monkeypatch):
    _all_ready(monkeypatch)
    monkeypatch.setattr(cc_env, "check_git", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "install_git",
                        lambda on_log=None: (False, "自动安装失败"))
    steps = []
    ready, _ = cc_env.deploy(on_step=lambda s, t, m: steps.append((s, t, m)))
    assert ready is True  # Git 失败不中止
    assert any(s[0] == "git" and s[1] == "warn" for s in steps)


def test_deploy_pastes_key(monkeypatch):
    monkeypatch.setattr(cc_env, "refresh_path", lambda: None)
    monkeypatch.setattr(cc_env, "check_node", lambda: (True, "v22.16.0"))
    monkeypatch.setattr(cc_env, "check_npm", lambda: (True, "10.9.0"))
    monkeypatch.setattr(cc_env, "check_git", lambda: (True, "2.47.0"))
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(cc_env, "write_env", lambda key, main=None, haiku=None: 11)
    monkeypatch.setattr(cc_env, "verify_key", lambda key: (True, ""))
    steps = []
    cc_env.deploy(key="sk-pasted-key-99",
                  on_step=lambda s, t, m: steps.append((s, t, m)))
    key_steps = [s for s in steps if s[0] == "key"]
    assert key_steps[0][1] == "info" and "11" in key_steps[0][2]
    assert key_steps[-1][1] == "ok"
    assert all("sk-pasted-key-99" not in s[2] for s in steps)  # 全 token 不落日志
    assert any("sk-p****" in s[2] for s in steps)


def test_deploy_key_verify_fail_still_ok(monkeypatch):
    monkeypatch.setattr(cc_env, "refresh_path", lambda: None)
    monkeypatch.setattr(cc_env, "check_node", lambda: (True, "v22"))
    monkeypatch.setattr(cc_env, "check_npm", lambda: (True, "10"))
    monkeypatch.setattr(cc_env, "check_git", lambda: (True, "2"))
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(cc_env, "write_env", lambda key, main=None, haiku=None: 11)
    monkeypatch.setattr(cc_env, "verify_key", lambda key: (False, "验证失败：网络"))
    steps = []
    ready, _ = cc_env.deploy(key="sk-x", on_step=lambda s, t, m: steps.append((s, t, m)))
    assert ready is True  # demo 同口径：验证不通过仍继续配置
    assert any(s[0] == "key" and s[1] == "warn" for s in steps)


def test_deploy_no_key_skips(monkeypatch):
    _all_ready(monkeypatch)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    steps = []
    cc_env.deploy(on_step=lambda s, t, m: steps.append((s, t, m)))
    assert steps[-1] == ("key", "skip", "未粘贴 Key——环境已装好；把 Key 粘到输入框点「验证 Key」即可")


def test_uninstall_all(monkeypatch):
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "uninstall_claude", lambda: (True, "未安装"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    monkeypatch.setattr(cc_env, "remove_mcp", lambda: (True, "已移除"))
    monkeypatch.setattr(cc_env, "_run", lambda *a, **k: (0, "", ""))
    monkeypatch.setattr(cc_env, "_setx", lambda n, v: True)
    monkeypatch.setattr(cc_env, "find_npm", lambda: "")
    steps = []
    snap = _env_snapshot()  # uninstall_all 真调 clear_env——快照防泄漏开发机真实配置
    try:
        ready, summary = cc_env.uninstall_all(on_step=lambda s, t, m: steps.append((s, t, m)))
    finally:
        _env_restore(snap)
    assert ready is True and "Node.js / Git 未卸载" in summary
    assert ("claude", "ok", "Claude Code 已卸载") in steps
    assert ("mcp", "ok", "小元AI 插件已移除") in steps
    assert any(s[0] == "env" and s[1] == "ok" for s in steps)


def test_uninstall_all_nothing_installed(monkeypatch):
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (False, "Claude Code 未安装"))
    monkeypatch.setattr(cc_env, "_run", lambda *a, **k: (0, "", ""))
    monkeypatch.setattr(cc_env, "_setx", lambda n, v: True)
    monkeypatch.setattr(cc_env, "find_npm", lambda: "")
    steps = []
    snap = _env_snapshot()
    try:
        cc_env.uninstall_all(on_step=lambda s, t, m: steps.append((s, t, m)))
    finally:
        _env_restore(snap)
    assert ("claude", "skip", "Claude Code 未安装（跳过）") in steps
    assert ("mcp", "skip", "小元AI 插件未注册（跳过）") in steps
