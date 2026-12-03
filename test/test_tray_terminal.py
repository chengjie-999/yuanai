# -*- coding: utf-8 -*-
"""发布版内置终端测试（2026-11-11）—— --no-agent 参数 / 自建控制台入口 / 托盘菜单 spawn（零网络）

运行：pytest test/test_tray_terminal.py -v
"""
import json
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))  # noqa: E402
sys.stdout.reconfigure(encoding='utf-8')

from agent import tray  # noqa: E402
from agent import terminal as tm  # noqa: E402


def test_terminal_no_agent_flag(monkeypatch):
    """--no-agent：REPL 不拉起后台 Agent（托盘进程已持云端连接，防双连互踢）"""
    monkeypatch.setattr(sys, "argv", ["yuan", "--no-agent"])
    args = tm.parse_args()
    assert args.no_agent is True
    monkeypatch.setattr(sys, "argv", ["yuan"])
    assert tm.parse_args().no_agent is False


def test_run_terminal_mode_calls_terminal(monkeypatch):
    called = {}

    async def fake_main():
        called["ok"] = True

    monkeypatch.setattr(tm, "main", fake_main)
    monkeypatch.setattr(tray, "_alloc_console", lambda: None)
    assert tray._run_terminal_mode() == 0
    assert called.get("ok") is True


def test_terminal_action_frozen_spawns_self(monkeypatch):
    """冻结 exe（#41 2026-11-14）：托盘「终端对话」优先 WT 标签页承载
    （--run-terminal --no-agent）；未装 WT 回落直接 spawn 自身自建控制台"""
    t = tray.AgentTray("ws://localhost", "1", "t")
    t._icon = SimpleNamespace(notify=lambda *a, **k: None)
    monkeypatch.setattr(tray.sys, "frozen", True, raising=False)
    monkeypatch.setattr(tray.sys, "executable", "C:/x/小元AI Agent.exe", raising=False)
    monkeypatch.setattr(tray.os, "name", "nt", raising=False)
    spawned = []

    # 无 WT：回落 Popen 自身（旧行为）
    monkeypatch.setattr(tray, "_open_in_windows_terminal", lambda *a, **k: False)
    monkeypatch.setattr(tray.subprocess, "Popen", lambda *a, **k: spawned.append(a))
    t._terminal_action()
    assert spawned and spawned[0][0][0].endswith("小元AI Agent.exe")
    assert "--run-terminal" in spawned[0][0]
    assert "--no-agent" in spawned[0][0]

    # 有 WT：wt 承载（exe 参数同款），不再直接 Popen
    spawned.clear()
    wt_calls = []
    monkeypatch.setattr(tray, "_open_in_windows_terminal",
                        lambda cmd, cwd, title="": wt_calls.append(cmd) or True)
    t._terminal_action()
    assert not spawned
    assert wt_calls and "--run-terminal" in wt_calls[0] and "--no-agent" in wt_calls[0]


def test_alloc_console_non_windows_noop(monkeypatch):
    monkeypatch.setattr(tray.os, "name", "posix")
    tray._alloc_console()  # 非 Windows 无操作，不抛异常


def test_native_cc_open_spawns_claude(monkeypatch):
    """托盘「Claude Code 原生终端」：探测 claude CLI → 新控制台窗口直接跑官方 TUI"""
    import shutil as sh
    t = tray.AgentTray("ws://localhost", "1", "t")
    notes = []
    t._icon = SimpleNamespace(notify=lambda msg, title: notes.append(msg))
    monkeypatch.setattr(sh, "which", lambda name: "C:/npm/claude")
    spawned = []
    monkeypatch.setattr(tray.subprocess, "Popen", lambda *a, **k: spawned.append((a, k)))
    t._on_native_cc_open(None, None)
    assert spawned and spawned[0][0][0][0] == "C:/npm/claude"
    if tray.os.name == "nt":
        assert "creationflags" in spawned[0][1]


def test_native_cc_open_missing_cli(monkeypatch):
    """T35 P0（2026-12-03）：未装 CC 不再只弹一句 npm 命令——通知 + 打开设置
    面板「Claude Code 环境」锚点（?ccenv），引导一键补全"""
    from agent import cc_env
    t = tray.AgentTray("ws://localhost", "1", "t")
    notes = []
    t._icon = SimpleNamespace(notify=lambda msg, title: notes.append(msg))
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    launched = []
    monkeypatch.setattr(cc_env, "launch_claude", lambda: launched.append(1))
    panels = []
    monkeypatch.setattr(tray.AgentTray, "_open_panel", lambda self, anchor="": panels.append(anchor))
    t._on_native_cc_open(None, None)
    assert not launched  # 未安装不 spawn 终端
    assert notes and "补全" in notes[0]  # 给出引导
    assert panels == ["?ccenv"]  # 面板锚点直达补全卡


# ==================== T35 P1 智能路由（2026-12-03） ====================

def _smart_tray(monkeypatch, pref=""):
    """智能路由测试基座：托盘实例 + 偏好打桩 + 面板/通知捕获 +
    防连点落盘打桩（T35 P1 冷却时间戳走文件，测试不碰真实 data 目录）"""
    from agent import cc_env
    t = tray.AgentTray("ws://localhost", "1", "t")
    notes = []
    t._icon = SimpleNamespace(notify=lambda msg, title: notes.append(msg))
    monkeypatch.setattr(tray, "load_terminal_pref", lambda: pref)
    monkeypatch.setattr(tray, "_terminal_in_cooldown", lambda: False)
    monkeypatch.setattr(tray, "_terminal_mark_launched", lambda: None)
    monkeypatch.setattr(t, "_terminal_action", lambda: notes.append("TUI"))
    panels = []
    monkeypatch.setattr(tray.AgentTray, "_open_panel",
                        lambda self, anchor="": panels.append(anchor))
    monkeypatch.setattr(cc_env, "launch_claude", lambda: notes.append("CC"))
    return t, notes, panels, cc_env


def test_smart_open_pref_tui_no_probe(monkeypatch):
    """偏好=内置终端 → 直接 TUI，不探测 CC 环境"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="tui")
    probed = []
    monkeypatch.setattr(cc_env, "check_claude", lambda: probed.append(1) or (True, "2"))
    t._smart_open_terminal()
    assert notes == ["TUI"] and not probed and not panels


def test_smart_open_pref_cc_missing_guides_panel(monkeypatch):
    """偏好=Claude Code 但未装 → 通知 + 面板补全锚点"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="cc")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    t._smart_open_terminal()
    assert panels == ["?ccenv"] and any("补全" in n for n in notes)


def test_smart_open_auto_ready_launches_cc(monkeypatch):
    """智能：CC 就绪（已装+Key+插件）→ 原生 CC"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (True, "sk-c****"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    t._smart_open_terminal()
    assert notes == ["CC"] and not panels


def test_smart_open_auto_missing_key_guides_panel(monkeypatch):
    """智能：CC 已装但缺 Key → 通知「环境不完整」+ 面板"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (False, "未配置"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    t._smart_open_terminal()
    assert panels == ["?ccenv"] and any("环境不完整" in n for n in notes)


def test_smart_open_auto_missing_mcp_guides_panel(monkeypatch):
    """智能：CC 已装、Key 已配但插件未注册 → 面板补齐"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (True, "sk-c****"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (False, "未注册"))
    t._smart_open_terminal()
    assert panels == ["?ccenv"] and any("环境不完整" in n for n in notes)


def test_smart_open_auto_no_claude_with_key_guides_panel(monkeypatch):
    """智能：未装但有 Key → 通知「首次使用约 2 分钟」+ 面板一键补全"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (True, "sk-c****"))
    t._smart_open_terminal()
    assert panels == ["?ccenv"] and any("2 分钟" in n for n in notes)


def test_smart_open_auto_no_key_falls_back_tui(monkeypatch):
    """智能：无凭证（未装+无 Key）→ 内置终端兜底（行为不变）"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (False, "未配置"))
    t._smart_open_terminal()
    assert notes == ["TUI"] and not panels


def test_smart_open_route_error_notifies(monkeypatch):
    """路由本身抛异常 → 通知失败，不崩托盘"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    t._smart_open_terminal()
    assert any("终端启动失败" in n for n in notes)


def test_terminal_pref_persistence(monkeypatch, tmp_path):
    """load/save_terminal_pref：合法值往返 + 非法值回落 + 与 enabled 节合并"""
    cfg = tmp_path / "agent_config.json"
    monkeypatch.setattr(tray, "_config_file", lambda: cfg)
    assert tray.load_terminal_pref() == ""  # 文件不存在 → 智能
    cfg.write_text('{"enabled": {"claude": true}, "terminal_pref": "tui"}',
                   encoding="utf-8")
    assert tray.load_terminal_pref() == "tui"
    tray.save_terminal_pref("cc")  # 读-改-写合并，不整覆盖 enabled 节
    saved = json.loads(cfg.read_text(encoding="utf-8"))
    assert saved["terminal_pref"] == "cc"
    assert saved["enabled"]["claude"] is True
    cfg.write_text('{"terminal_pref": "hack"}', encoding="utf-8")
    assert tray.load_terminal_pref() == ""  # 非法值回落智能
    tray.save_terminal_pref("")
    assert json.loads(cfg.read_text(encoding="utf-8"))["terminal_pref"] == ""


def test_smart_open_cooldown_blocks_rapid_clicks(monkeypatch):
    """防连点（2026-11-12 落盘统一 T35 P1）：冷却期内重复激活只通知不重开——
    托盘左键双击=两次激活，第二个只弹「已打开」提示，什么都不启动"""
    t, notes, panels, cc_env = _smart_tray(monkeypatch, pref="cc")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(tray, "_terminal_in_cooldown", lambda: True)  # 刚开过
    t._smart_open_terminal()
    assert notes and "防连点" in notes[0]
    assert not panels and "CC" not in notes  # 什么都没启动


def test_terminal_cooldown_stamp_file_shared(monkeypatch, tmp_path):
    """落盘冷却（T35 P1）：托盘与 --open-terminal 第二实例共读同一时间戳文件，
    双击托盘图标/双击桌面图标都只开一个终端窗口"""
    monkeypatch.setattr(tray, "_config_file", lambda: tmp_path / "agent_config.json")
    assert tray._terminal_in_cooldown() is False  # 无文件 → 不在冷却
    tray._terminal_mark_launched()
    assert tray._terminal_in_cooldown() is True
    import time
    (tmp_path / "terminal_launch.json").write_text(
        json.dumps({"t": time.time() - 10}), encoding="utf-8")  # 10 秒前
    assert tray._terminal_in_cooldown() is False  # 冷却过了正常开


# ==================== T35 P1 桌面图标直达终端（--open-terminal） ====================

def _standalone_patch(monkeypatch, pref=""):
    """独立路由测试基座：偏好/cc 探测/启动/通知全打桩（无托盘实例）"""
    from agent import cc_env
    monkeypatch.setattr(tray, "_terminal_in_cooldown", lambda: False)
    monkeypatch.setattr(tray, "_terminal_mark_launched", lambda: None)
    monkeypatch.setattr(tray, "load_terminal_pref", lambda: pref)
    boxes, panels, tui, ccs = [], [], [], []
    monkeypatch.setattr(tray, "_msgbox", lambda msg, title: boxes.append(msg))
    monkeypatch.setattr(tray, "_open_tray_panel", lambda anchor="": panels.append(anchor))
    monkeypatch.setattr(tray, "_spawn_builtin_terminal", lambda notify: tui.append(1))
    monkeypatch.setattr(cc_env, "launch_claude", lambda: ccs.append(1))
    return cc_env, boxes, panels, tui, ccs


def test_open_terminal_flag_routes_before_mutex(monkeypatch):
    """main() --open-terminal 分支：在单实例保护/argparse 之前就走独立路由
    并退出——桌面图标双击=两次启动也各走各的，不被互斥体拦成「已经在运行了」"""
    calls, ensures = [], []
    monkeypatch.setattr(tray, "_standalone_smart_open_terminal", lambda: calls.append(1))
    monkeypatch.setattr(tray, "_ensure_tray_running", lambda: ensures.append(1))
    monkeypatch.setattr(tray.sys, "argv", ["小元AI Agent.exe", "--open-terminal"])

    def fake_exit(code=0):
        raise SystemExit(code)

    monkeypatch.setattr(tray.sys, "exit", fake_exit)
    with pytest.raises(SystemExit):
        tray.main()
    assert calls == [1] and ensures == [1]


def test_standalone_auto_ready_launches_cc(monkeypatch):
    """桌面图标智能：CC 就绪（已装+Key+插件）→ 原生 CC，无弹窗无面板"""
    cc_env, boxes, panels, tui, ccs = _standalone_patch(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (True, "sk-c****"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    tray._standalone_smart_open_terminal()
    assert ccs == [1] and not boxes and not panels and not tui


def test_standalone_missing_key_msgbox_and_panel(monkeypatch):
    """桌面图标智能：已装缺 Key → MessageBox + 打开托盘面板补全卡"""
    cc_env, boxes, panels, tui, ccs = _standalone_patch(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (True, "2.0.1"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (False, "未配置"))
    monkeypatch.setattr(cc_env, "check_mcp", lambda: (True, "已注册"))
    tray._standalone_smart_open_terminal()
    assert panels == ["?ccenv"] and any("环境不完整" in b for b in boxes)
    assert not ccs and not tui


def test_standalone_no_key_falls_back_tui(monkeypatch):
    """桌面图标智能：无凭证（未装+无 Key）→ 内置终端兜底（无凭证用户行为不变）"""
    cc_env, boxes, panels, tui, ccs = _standalone_patch(monkeypatch, pref="")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    monkeypatch.setattr(cc_env, "check_key", lambda: (False, "未配置"))
    tray._standalone_smart_open_terminal()
    assert tui == [1] and not boxes and not panels and not ccs


def test_standalone_pref_cc_missing_guides(monkeypatch):
    """桌面图标偏好=CC 但未装 → MessageBox + 面板补全锚点"""
    cc_env, boxes, panels, tui, ccs = _standalone_patch(monkeypatch, pref="cc")
    monkeypatch.setattr(cc_env, "check_claude", lambda: (False, "未安装"))
    tray._standalone_smart_open_terminal()
    assert panels == ["?ccenv"] and any("补全" in b for b in boxes) and not ccs


def test_standalone_cooldown_silent_exit(monkeypatch):
    """桌面图标双击=两次启动：冷却期内第二实例静默退出（不弹窗不开终端不探测）"""
    cc_env, boxes, panels, tui, ccs = _standalone_patch(monkeypatch, pref="")
    monkeypatch.setattr(tray, "_terminal_in_cooldown", lambda: True)
    monkeypatch.setattr(cc_env, "check_claude",
                        lambda: (_ for _ in ()).throw(RuntimeError("冷却期内不该探测")))
    tray._standalone_smart_open_terminal()  # 不抛、无动作
    assert not boxes and not panels and not tui and not ccs


def test_enable_console_vt_sets_dark_shell(monkeypatch):
    """自建控制台暗色壳（2026-11-12 用户拍板）：SetConsoleTextAttribute 黑底
    亮灰字 0x07——不随系统 conhost 默认主题（可能是浅色）走"""
    calls = []

    class _K:
        def GetStdHandle(self, h):
            return 77

        def GetConsoleMode(self, h, ref):
            return True

        def SetConsoleMode(self, h, m):
            calls.append(("mode", m))

        def SetConsoleTextAttribute(self, h, attr):
            calls.append(("attr", attr))

    fake_ctypes = SimpleNamespace(
        windll=SimpleNamespace(kernel32=_K()),
        c_uint32=lambda: SimpleNamespace(value=0),
        byref=lambda x: x,
    )
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes)
    monkeypatch.setattr(tray.os, "name", "nt")
    tray._enable_console_vt()
    assert ("attr", 0x07) in calls      # 暗色壳已设置
    assert any(c[0] == "mode" for c in calls)  # VT 处理同开
