# -*- coding: utf-8 -*-
"""本地设置面板测试（2026-11-11 网页化）——状态/开关/工作目录/重注册/更新/退出（零网络）

运行：pytest test/test_panel.py -v
"""
import json
import os
import sys
import urllib.request
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))  # noqa: E402
sys.stdout.reconfigure(encoding='utf-8')

from agent.panel import PanelServer  # noqa: E402


class FakeTray:
    """面板 API 依赖的托盘最小面"""

    def __init__(self):
        self.toggles = {"analysis": True, "collection": True, "automation": True, "claude": True}
        self._status = "online"
        self._profile_label = "测试用户"
        self._update_available = None
        self._update_forced = False
        # T61-C3（2026-12-10）：设备码配对状态（面板 /api/pair 数据源）
        self._pair_state = {"state": "idle", "code": "", "error": ""}
        self.server_url = "wss://example.test"
        self.agent_id = "1"
        self.agent_token = "s"
        self.saved = []
        self.restarted = []
        self.updated = []

    def _trigger_restart(self):
        self.restarted.append(1)

    def _restart_loops(self):
        self.restarted.append(1)

    def _start_pairing(self):
        self._pair_state.update(state="pairing", code="", error="")

    def _check_update_once(self, manual=False):
        self._update_available = "20261111"

    def _do_update(self):
        self.updated.append(1)


@pytest.fixture
def panel(monkeypatch, tmp_path):
    """起真实本地 HTTP 服务（127.0.0.1 随机端口），托盘逻辑全部打桩"""
    import agent.tray as tray_mod
    tray = FakeTray()
    # save_toggles 落盘到 tmp（面板 toggle API 会调 tray.save_toggles）
    monkeypatch.setattr(tray_mod, "save_toggles", lambda toggles: tray.saved.append(dict(toggles)))
    # T35 P1 默认方式：面板读写走打桩（不碰真实 agent_config.json）
    tray.prefs = {"v": ""}
    monkeypatch.setattr(tray_mod, "load_terminal_pref", lambda: tray.prefs["v"])
    monkeypatch.setattr(tray_mod, "save_terminal_pref", lambda p: tray.prefs.__setitem__("v", p))

    def fake_pick(*a, **k):
        return "C:\\Users\\test\\repo"

    import agent.cc_workspace as ccw
    monkeypatch.setattr(ccw, "pick_directory", fake_pick)
    monkeypatch.setattr(ccw, "set_project_dir", lambda p: p)  # 校验不依赖真实目录

    srv = PanelServer(tray)
    srv.start()
    yield srv, tray
    srv.stop()


def _get(url, expect=200):
    with urllib.request.urlopen(url, timeout=5) as r:
        body = r.read()
        if "application/json" in (r.headers.get("Content-Type") or ""):
            return r.status, json.loads(body)
        return r.status, body


def _post(url, body=None, expect=200):
    data = json.dumps(body or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def test_panel_page_served(panel):
    srv, _ = panel
    status, body = _get(srv.url)
    assert status == 200
    html = body.decode("utf-8")
    assert "小元AI Agent 设置" in html
    assert "--accent" in html          # 网站配色变量对齐
    assert "breathe" in html           # 吉祥物呼吸核心
    assert "选择文件夹" in html


def test_status_endpoint(panel):
    srv, _ = panel
    status, data = _get(f"http://127.0.0.1:{srv._port}/api/status")
    assert status == 200 and data["ok"] is True
    assert data["status"] == "online"
    assert data["profile"] == "测试用户"
    assert data["toggles"]["claude"] is True


def test_toggle_switch(panel):
    srv, tray = panel
    status, data = _post(f"http://127.0.0.1:{srv._port}/api/toggle",
                         {"key": "claude", "enabled": False})
    assert status == 200 and data["ok"] is True
    assert tray.toggles["claude"] is False
    assert tray.restarted  # 开关切换 → 重连生效


def test_toggle_unknown_key(panel):
    srv, _ = panel
    status, data = _post(f"http://127.0.0.1:{srv._port}/api/toggle",
                         {"key": "hacker", "enabled": True})
    assert data["ok"] is False


def test_pick_workspace(panel):
    srv, _ = panel
    status, data = _post(f"http://127.0.0.1:{srv._port}/api/pick-workspace")
    assert data["ok"] is True and "repo" in data["path"]


def test_pair_state_and_restart(panel):
    """T61-C3（2026-12-10）：配对卡端点——状态直出 + 重新配对触发（替换旧 /api/reinstall）"""
    srv, _ = panel
    status, data = _get(f"http://127.0.0.1:{srv._port}/api/pair")
    assert status == 200 and data["state"] == "idle"
    status, data2 = _post(f"http://127.0.0.1:{srv._port}/api/pair-restart", {})
    assert data2["ok"] is True
    status, data3 = _get(f"http://127.0.0.1:{srv._port}/api/pair")
    assert data3["state"] == "pairing"


def test_check_update(panel):
    srv, _ = panel
    status, data = _post(f"http://127.0.0.1:{srv._port}/api/check-update")
    assert data["update_available"] is True and data["version"] == "20261111"


def test_404(panel):
    srv, _ = panel
    try:
        _get(f"http://127.0.0.1:{srv._port}/nope")
        assert False
    except urllib.error.HTTPError as e:
        assert e.code == 404


# ==================== Claude Code 环境页（T35 P0） ====================

def _cc_patch(monkeypatch):
    """cc_env 全部打桩（面板端点不跑真实子进程）"""
    import agent.cc_env as cc_env_mod
    canned = {"node": {"ok": True, "text": "v22.16.0"},
              "npm": {"ok": True, "text": "10.9.0"},
              "git": {"ok": True, "text": "2.47.0"},
              "claude": {"ok": True, "text": "2.0.1"},
              "mcp": {"ok": True, "text": "已注册"},
              "key": {"ok": False, "text": "未配置"}}
    monkeypatch.setattr(cc_env_mod, "scan", lambda: canned)
    monkeypatch.setattr(cc_env_mod, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env_mod, "launch_claude", lambda: None)
    return cc_env_mod


def test_cc_env_page_and_scan(panel, monkeypatch):
    srv, _ = panel
    _cc_patch(monkeypatch)
    status, body = _get(srv.url)
    assert "Claude Code 环境" in body.decode("utf-8")
    assert "card-ccenv" in body.decode("utf-8")
    assert "打开终端默认方式" in body.decode("utf-8")  # T35 P1 偏好单选组
    status, data = _get(f"http://127.0.0.1:{srv._port}/api/cc-env")
    assert status == 200 and data["ok"] is True
    assert data["checks"]["node"]["ok"] is True
    assert data["state"]["running"] is False
    assert data["pref"] == "auto"  # 未设置 → 智能


def test_cc_deploy_validation(panel, monkeypatch):
    srv, _ = panel
    _cc_patch(monkeypatch)
    base = f"http://127.0.0.1:{srv._port}"
    status, data = _post(base + "/api/cc-env/deploy", {"key": "notsk"})
    assert data["ok"] is False and "sk-" in data["error"]
    status, data = _post(base + "/api/cc-env/deploy", {"main_model": "a;rm -rf"})
    assert data["ok"] is False and "模型" in data["error"]


def test_cc_deploy_run_and_poll(panel, monkeypatch):
    srv, _ = panel
    cc_env_mod = _cc_patch(monkeypatch)

    def fake_deploy(key="", main=None, haiku=None, on_step=None):
        on_step("node", "skip", "Node.js v22.16.0 已就绪")
        return True, "环境就绪——点「打开终端」直接进 Claude Code"

    monkeypatch.setattr(cc_env_mod, "deploy", fake_deploy)
    base = f"http://127.0.0.1:{srv._port}"
    status, data = _post(base + "/api/cc-env/deploy", {"key": "sk-test123"})
    assert status == 200 and data["ok"] is True
    import time
    st = None
    for _ in range(50):
        _, st = _get(base + "/api/cc-env")
        if not st["state"]["running"]:
            break
        time.sleep(0.1)
    assert st["state"]["result"] == "环境就绪——点「打开终端」直接进 Claude Code"
    assert any("Node.js" in ln for ln in st["state"]["log"])
    assert "sk-test123" not in json.dumps(st)  # key 零泄漏


def test_cc_deploy_busy_rejected(panel, monkeypatch):
    srv, _ = panel
    cc_env_mod = _cc_patch(monkeypatch)
    import time

    def slow_deploy(key="", main=None, haiku=None, on_step=None):
        time.sleep(0.4)
        return True, "ok"

    monkeypatch.setattr(cc_env_mod, "deploy", slow_deploy)
    base = f"http://127.0.0.1:{srv._port}"
    _, data = _post(base + "/api/cc-env/deploy")
    assert data["ok"] is True
    _, data2 = _post(base + "/api/cc-env/deploy")
    assert data2["ok"] is False and "已有任务" in data2["error"]


def test_cc_verify_key_endpoint(panel, monkeypatch):
    srv, _ = panel
    cc_env_mod = _cc_patch(monkeypatch)
    monkeypatch.setattr(cc_env_mod, "verify_key", lambda key: (True, ""))
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)  # configured 判定看真实 env（开发机已配置会误判）
    base = f"http://127.0.0.1:{srv._port}"
    status, data = _post(base + "/api/cc-env/verify-key", {"key": "sk-test123"})
    assert data["ok"] is True and data["valid"] is True
    assert data["configured"] is False
    status, data = _post(base + "/api/cc-env/verify-key", {"key": ""})
    assert data["ok"] is False and "粘贴" in data["error"]
    status, data = _post(base + "/api/cc-env/verify-key", {"key": "bad"})
    assert data["ok"] is False and "sk-" in data["error"]


def test_cc_open_terminal_endpoint(panel, monkeypatch):
    srv, _ = panel
    cc_env_mod = _cc_patch(monkeypatch)
    base = f"http://127.0.0.1:{srv._port}"
    opened = []
    monkeypatch.setattr(cc_env_mod, "launch_claude", lambda: opened.append(1))
    status, data = _post(base + "/api/cc-env/open-terminal")
    assert data["ok"] is True and opened
    monkeypatch.setattr(cc_env_mod, "check_claude", lambda: (False, "未安装"))
    status, data = _post(base + "/api/cc-env/open-terminal")
    assert data["ok"] is False and "补全" in data["error"]


def test_cc_pref_endpoint(panel, monkeypatch):
    """T35 P1：默认方式读写——POST 保存（auto 落 ""）、非法值拒绝、GET 回显"""
    srv, tray = panel
    _cc_patch(monkeypatch)
    base = f"http://127.0.0.1:{srv._port}"
    status, data = _post(base + "/api/cc-env/pref", {"pref": "tui"})
    assert data["ok"] is True and tray.prefs["v"] == "tui"
    status, data = _post(base + "/api/cc-env/pref", {"pref": "auto"})
    assert data["ok"] is True and tray.prefs["v"] == ""  # 智能存空串
    status, data = _post(base + "/api/cc-env/pref", {"pref": "hack"})
    assert data["ok"] is False and "取值" in data["error"]
    tray.prefs["v"] = "cc"
    status, data = _get(base + "/api/cc-env")
    assert data["pref"] == "cc"  # GET 回显当前默认方式


def test_cc_uninstall_run_and_poll(panel, monkeypatch):
    srv, _ = panel
    cc_env_mod = _cc_patch(monkeypatch)

    def fake_uninstall(on_step=None):
        on_step("claude", "ok", "Claude Code 已卸载")
        return True, "已还原（Node.js / Git 未卸载）"

    monkeypatch.setattr(cc_env_mod, "uninstall_all", fake_uninstall)
    base = f"http://127.0.0.1:{srv._port}"
    status, data = _post(base + "/api/cc-env/uninstall")
    assert data["ok"] is True
    import time
    st = None
    for _ in range(50):
        _, st = _get(base + "/api/cc-env")
        if not st["state"]["running"]:
            break
        time.sleep(0.1)
    assert st["state"]["result"] == "已还原（Node.js / Git 未卸载）"
    assert any("已卸载" in ln for ln in st["state"]["log"])
