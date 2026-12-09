"""系统托盘程序：Windows 任务栏右下角图标，管理 Agent 生命周期（傻瓜化发布版）

- 首次启动无身份 → 弹窗输入安装码自动注册（后台「Agent 管理」页签发）
- 托盘菜单勾选各 Agent 开关（数据分析/采集脚本工具 + 自动化 + Claude Code），持久化 data/agent_config.json
- 二合一进程：mode=claude 请求走本机 Claude Code 桥接分支，其余走统筹 Agent
"""

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import pystray
from pystray import Menu as TrayMenu
from pystray import MenuItem
from PIL import Image, ImageDraw

logger = logging.getLogger("agent.tray")

# 当前版本（打包发布时更新；云端 downloads/version.json 由网页上传时写入）
AGENT_VERSION = "--help"


def _ver_lt(a: str, b: str) -> bool:
    """简单版本比较（1.2.3 三段数字，缺段补 0）"""
    try:
        pa = [int(x) for x in str(a).split(".")]
        pb = [int(x) for x in str(b).split(".")]
    except ValueError:
        return str(a) != str(b)  # 非数字版本号：不同即视为需要更新
    n = max(len(pa), len(pb))
    pa += [0] * (n - len(pa))
    pb += [0] * (n - len(pb))
    return pa < pb


def _pid_alive(pid: int) -> bool:
    """进程存活探测（_cleanup_mei_residue 用）：Windows OpenProcess 查句柄；
    非 Windows 走 os.kill(0)；探测失败一律视为存活（宁留不删——误删代价远大于残留）。"""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        ctypes.windll.kernel32.CloseHandle(h)
        return True
    except Exception:
        return True


def _cleanup_mei_residue():
    """更新器自愈（P0）：清理 %TEMP%\\_MEI* 残留——PyInstaller 单文件模式崩溃/
    更新被中断会遗留解包目录，残留冲突可致新包启动即崩（DLL 加载失败）。
    启动与更新前调用；跳过两类目录：① 当前进程自己的解包目录 ② 目录名
    _MEI{pid} 对应的进程仍存活（终端子进程/并发实例正在用——2026-11-12
    事故：误删在用的父进程解包目录 → 残缺目录被下次启动复用 → _tcl_data
    缺失启动即崩）；任何异常静默不影响主流程。"""
    try:
        import glob
        import re
        import shutil
        import tempfile
        meipass = getattr(sys, "_MEIPASS", "") or ""
        keep = os.path.normcase(os.path.abspath(meipass)) if meipass else ""
        temp_dir = os.environ.get("TEMP") or os.environ.get("TMP") or tempfile.gettempdir()
        removed = 0
        for d in glob.glob(os.path.join(temp_dir, "_MEI*")):
            try:
                if keep and os.path.normcase(os.path.abspath(d)) == keep:
                    continue  # 当前进程自己的解包目录不能删
                m = re.match(r"_MEI(\d+)$", os.path.basename(d))
                if m and _pid_alive(int(m.group(1))):
                    continue  # 存活进程在用：删了会残缺（宁留不删）
                if os.path.isdir(d):
                    shutil.rmtree(d, ignore_errors=True)
                    removed += 1
                    logger.info("已清理残留临时目录: %s", d)
            except Exception:
                pass
        if removed:
            logger.info("更新器自愈：清理了 %d 个 _MEI 残留目录", removed)
    except Exception:
        pass


# ==================== 终端入口防连点（2026-11-12，T35 P1 落盘统一） ====================
# 托盘左键双击=两次激活、桌面图标双击=两次启动（--open-terminal 第二实例）——
# 冷却时间戳落盘共享（data/terminal_launch.json），跨进程也只开一个终端窗口
_TERMINAL_LAUNCH_COOLDOWN = 1.5  # 秒（双击间隔 ~300ms，正常用后再开 >1.5s 不受影响）

# ==================== 单实例保护（2026-11-09 多开根治） ====================
_SINGLE_MUTEX_NAME = "XiaoYuanAI-Agent-SingleInstance"
_SINGLE_INSTANCE_HANDLE = None  # 持住句柄防 GC 提前释放互斥体


def _acquire_single_instance(wait_s: float = 0.5):
    """Windows 命名互斥体单实例保护：返回 (句柄|None, 是否第二实例)。
    已存在时等 wait_s 秒再判一次（覆盖极端交接窗口；互斥体是内核对象，
    进程退出自动释放，无残留死锁）。非 Windows 恒放行。"""
    if os.name != "nt":
        return None, False
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        ERROR_ALREADY_EXISTS = 183
        handle = kernel32.CreateMutexW(None, False, _SINGLE_MUTEX_NAME)
        if kernel32.GetLastError() != ERROR_ALREADY_EXISTS:
            return handle, False
        deadline = time.time() + wait_s
        while time.time() < deadline:
            time.sleep(0.1)
            try:
                kernel32.CloseHandle(handle)
            except Exception:
                pass
            handle = kernel32.CreateMutexW(None, False, _SINGLE_MUTEX_NAME)
            if kernel32.GetLastError() != ERROR_ALREADY_EXISTS:
                return handle, False
        return None, True
    except Exception:
        return None, False


def _notify_already_running() -> None:
    """第二实例提示（MessageBox 前台可见——此时托盘气泡尚不可靠）"""
    _msgbox("小元AI Agent 已经在运行了：\n\n请查看任务栏右下角的托盘图标。\n"
            "刚启动时解压加载需要几秒，图标出现前请勿重复双击。",
            "小元AI Agent")


def _inputbox_ps(title: str, prompt: str) -> str:
    """独立进程文本输入框（Microsoft.VisualBasic InputBox 经 PowerShell 弹出，
    结果 UTF-8 临时文件传回）——绕开 pystray 回调线程弹 tkinter 无焦点不可用
    （2026-11-09 vault 教训）与控制台 GBK 编码坑。用户取消/失败返回空串。"""
    if os.name != "nt":
        return ""
    import tempfile
    prompt = str(prompt).replace("'", "''").replace("\n", " ")
    title = str(title).replace("'", "''")
    out_file = os.path.join(tempfile.gettempdir(), f"yuanai_input_{os.getpid()}.txt")
    try:
        os.remove(out_file)
    except OSError:
        pass
    ps = (
        "Add-Type -AssemblyName Microsoft.VisualBasic | Out-Null;"
        f"$r = [Microsoft.VisualBasic.Interaction]::InputBox('{prompt}', '{title}');"
        "if ($r -ne '') {"
        # UTF8Encoding($false) = 无 BOM（Encoding.UTF8 自带 BOM 会污染首字符，
        # 与 pick_directory 同款坑 2026-11-11）
        f"[System.IO.File]::WriteAllText('{out_file}', $r, "
        "([System.Text.UTF8Encoding]::new($false)))"
        "}"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps],
                       capture_output=True, timeout=300,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return ""
    try:
        with open(out_file, "r", encoding="utf-8") as f:
            value = f.read().strip().lstrip("﻿")  # 双保险：残留 BOM 也剥
        os.remove(out_file)
        return value
    except OSError:
        return ""


def _alloc_console() -> None:
    """窗口化 exe 自建控制台（发布版内置终端 2026-11-11）：AllocConsole 挂接
    新控制台窗口，再把 Python 层 stdin/stdout/stderr 指到 CONIN$/CONOUT$
    （windowed 模式下它们为 None/已被指到 devnull）。非 Windows 无操作。

    2026-11-12 补 VT 模式（#13 根因修）：GUI 程序 AllocConsole 自建的控制台
    默认不开启 VT 处理——ANSI 色码原样显示 [90m 乱码、prompt_toolkit 控制台
    模式初始化失败回退。显式开 ENABLE_VIRTUAL_TERMINAL_PROCESSING/INPUT
    后托盘「终端对话」直接全功能。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.AllocConsole()
        sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace",
                          buffering=1)
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace",
                          buffering=1)
        # Textual WindowsDriver 读 sys.__stdout__/__stdin__（非 sys.stdout）——
        # windowed 启动时它们是 None，v4 渲染层在此路径必崩。补指到位
        # （2026-11-15 审查修复；v3 ptk 路径用 sys.stdout 本就不受影响）
        sys.__stdout__ = sys.stdout
        sys.__stderr__ = sys.stderr
        sys.__stdin__ = sys.stdin
        _enable_console_vt()
    except Exception:
        pass  # 控制台建立失败：按窗口化模式静默继续（终端内容仍可经日志排查）


def _enable_console_vt() -> None:
    """控制台 VT 处理开启（输出 0x0004 ENABLE_VIRTUAL_TERMINAL_PROCESSING +
    输入 0x0200 ENABLE_VIRTUAL_TERMINAL_INPUT）+ 暗色壳（2026-11-12 用户拍板：
    SetConsoleTextAttribute 黑底亮灰字 0x07——不随系统 conhost 默认主题走
    （可能是浅色），与终端内 TERMINAL_DARK=1 暗色主题一致）。幂等，失败静默。"""
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        for handle_kind, flag in ((-11, 0x0004), (-10, 0x0200)):
            h = kernel32.GetStdHandle(handle_kind)
            mode = ctypes.c_uint32()
            if not h or not kernel32.GetConsoleMode(h, ctypes.byref(mode)):
                continue
            if not (mode.value & flag):
                kernel32.SetConsoleMode(h, mode.value | flag)
        h_out = kernel32.GetStdHandle(-11)
        if h_out:
            kernel32.SetConsoleTextAttribute(h_out, 0x07)
    except Exception:
        pass


def _open_in_windows_terminal(cmd: list, cwd: str, title: str = "小元AI") -> bool:
    """Windows Terminal 承载（#36 2026-11-12，用户拍板「先做好 win」）：
    wt.exe 新标签跑终端命令——与用户手动开 WT 跑 yuan 体验完全一致（颜色/
    ↑↓ 历史/多行全功能）。未装 WT 返回 False（调用方回落 CREATE_NEW_CONSOLE）。"""
    if os.name != "nt":
        return False
    try:
        import shutil
        wt = shutil.which("wt.exe") or shutil.which("wt")
        if not wt:
            return False
        subprocess.Popen([wt, "new-tab", "--title", title, "-d", cwd] + cmd,
                         stdin=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def _get_std_handle(kind: int) -> int:
    """Win32 GetStdHandle（kind: -10 输入 / -11 输出 / -12 错误；测试可注入）。
    有效返回句柄值，无句柄/异常返回 0。"""
    try:
        import ctypes
        return ctypes.windll.kernel32.GetStdHandle(kind) or 0
    except Exception:
        return 0


def _stdio_attached() -> bool:
    """stdio 是否有有效宿主（#41 2026-11-14 管道感知；2026-11-15 加固）：
    ① Win32 GetStdHandle 检测宿主句柄——PyInstaller windowed 引导器把
    sys.stdout 置 None，但从 WT 标签页/IDE 集成终端启动时 STD 句柄仍是
    继承的有效管道（复用宿主窗口才是「内嵌标签页」理想态，此前会误判
    无宿主去 AllocConsole 开新窗口）；② Python 层 stdio 有效兜底。
    双击启动的 GUI 进程两者皆无 → False（自建控制台）。"""
    if os.name == "nt":
        for kind in (-11, -10):  # STD_OUTPUT_HANDLE / STD_INPUT_HANDLE
            h = _get_std_handle(kind)
            if h and h not in (0, -1):
                return True
    try:
        for s in (sys.stdout, sys.stderr):
            if s is None:
                continue
            try:
                if s.fileno() >= 0:
                    return True
            except Exception:
                pass
        return False
    except Exception:
        return False


def _python_stdio_ok() -> bool:
    """Python 层 stdio 是否可用（windowed 引导器置 None 时为 False）"""
    try:
        return (sys.stdout is not None and sys.stderr is not None
                and sys.stdout.fileno() >= 0 and sys.stderr.fileno() >= 0)
    except Exception:
        return False


def _attach_host_stdio(force: bool = False) -> None:
    """windowed exe 从 WT/IDE 终端启动：Python 层 stdio 为 None（引导器置空）
    但宿主 STD 句柄有效——挂回宿主管道（#41 内嵌标签页关键适配；Textual
    WindowsDriver 依赖 sys.__stdout__，一并恢复）。幂等：stdio 已可用则跳过；
    force=True（--run-mcp 等协议入口）：即使已指向 devnull 也强制挂回宿主
    管道——协议走 stdout 绝不能被 devnull 顶掉。"""
    if os.name != "nt" or (_python_stdio_ok() and not force):
        return
    try:
        import msvcrt
        h_out = _get_std_handle(-11)
        if h_out and h_out not in (0, -1):
            fd = msvcrt.open_osfhandle(h_out, os.O_WRONLY)
            stream = os.fdopen(fd, "w", encoding="utf-8", errors="replace",
                               buffering=1)
            sys.stdout = stream
            sys.stderr = stream
        h_in = _get_std_handle(-10)
        if h_in and h_in not in (0, -1):
            fd = msvcrt.open_osfhandle(h_in, os.O_RDONLY)
            sys.stdin = os.fdopen(fd, "r", encoding="utf-8", errors="replace")
        sys.__stdout__ = sys.stdout
        sys.__stderr__ = sys.stderr
        sys.__stdin__ = sys.stdin
    except Exception:
        pass


def _run_terminal_mode() -> int:
    """发布版内置终端入口：跑 agent.terminal REPL。
    #41 管道感知（2026-11-15 加固）：① GetStdHandle 检测宿主（windowed 引导
    器置空 sys.stdout 但句柄仍在——WT/IDE 内嵌标签页）→ 挂回宿主管道复用
    宿主窗口；② 无宿主（双击启动）→ 自建控制台兜底。
    spawn 侧传 --no-agent（托盘进程已持有云端连接，避免双连互踢）"""
    if not _stdio_attached():
        _alloc_console()
    else:
        _attach_host_stdio()  # 幂等：Python 层 stdio 已可用则跳过
    import asyncio
    from agent.terminal import main as terminal_main
    try:
        asyncio.run(terminal_main())
        return 0
    except KeyboardInterrupt:
        return 0


def _run_script_allowed(script_path: str, root: str) -> bool:
    """冻结模式 --run-script 白名单校验（S5.1 L1）：
    realpath 必须落在内置脚本目录（agent/datanalysis/scripts|crawl、skills）内"""
    allowed = [os.path.realpath(os.path.join(root, r)) for r in
               ("agent/datanalysis/scripts", "agent/datanalysis/crawl", "skills")]
    p = os.path.realpath(script_path)
    return any(p == a or p.startswith(a + os.sep) for a in allowed)

# 状态颜色（离线=灰环灰球；在线=绿环；执行=黄环——2026-11-08 图标定版）
GREEN = (76, 175, 80)
YELLOW = (255, 152, 0)
GRAY = (158, 158, 158)

ROOT_DIR = Path(__file__).resolve().parent.parent
ICON_PATH = ROOT_DIR / "data" / "agent_icon.png"

# Agent 开关选项（claude 是二合一分支，不进 capabilities）
AGENT_OPTIONS = [
    {"key": "analysis", "label": "数据分析", "cap": "analysis"},
    {"key": "collection", "label": "数据采集", "cap": "collection"},
    {"key": "automation", "label": "自动化", "cap": "automation"},
    {"key": "claude", "label": "Claude Code", "cap": None},
]

# 配置持久化：data/agent_config.json（与身份文件同目录）
def _config_file() -> Path:
    from utils.data_path import root_path
    return Path(root_path()) / "data" / "agent_config.json"


def load_toggles() -> dict:
    """读取 Agent 开关配置，缺省全部开启"""
    defaults = {o["key"]: True for o in AGENT_OPTIONS}
    try:
        if _config_file().is_file():
            saved = json.loads(_config_file().read_text(encoding="utf-8"))
            if isinstance(saved.get("enabled"), dict):
                for k in defaults:
                    if k in saved["enabled"]:
                        defaults[k] = bool(saved["enabled"][k])
    except Exception as e:
        logger.warning("读取 Agent 配置失败，使用默认值: %s", e)
    return defaults


def save_toggles(toggles: dict):
    """保存 Agent 开关配置（读-改-写合并——文件里还有 vault 等其它节，不能整覆盖）"""
    try:
        _config_file().parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if _config_file().is_file():
            try:
                data = json.loads(_config_file().read_text(encoding="utf-8"))
            except Exception:
                data = {}
        if not isinstance(data, dict):
            data = {}
        data["enabled"] = toggles
        _config_file().write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning("保存 Agent 配置失败: %s", e)


def load_terminal_pref() -> str:
    """「打开终端」默认方式（T35 P1，2026-12-03）："" = 智能（CC 优先）、
    "cc" = Claude Code、"tui" = 内置终端。设置面板可改；异常回落智能。"""
    try:
        if _config_file().is_file():
            data = json.loads(_config_file().read_text(encoding="utf-8"))
            pref = str(data.get("terminal_pref") or "")
            return pref if pref in ("", "cc", "tui") else ""
    except Exception as e:
        logger.warning("读取终端默认方式失败，使用智能路由: %s", e)
    return ""


def save_terminal_pref(pref: str) -> None:
    """保存「打开终端」默认方式（读-改-写合并，与 save_toggles 同口径）"""
    try:
        _config_file().parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if _config_file().is_file():
            try:
                data = json.loads(_config_file().read_text(encoding="utf-8"))
            except Exception:
                data = {}
        if not isinstance(data, dict):
            data = {}
        data["terminal_pref"] = pref
        _config_file().write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning("保存终端默认方式失败: %s", e)


# ---- 终端启动冷却（T35 P1 落盘统一）----

def _terminal_cooldown_path() -> str:
    return os.path.join(os.path.dirname(_config_file()), "terminal_launch.json")


def _terminal_in_cooldown() -> bool:
    """冷却期内？（托盘实例与 --open-terminal 第二实例共读同一落盘时间戳，
    双击托盘图标/双击桌面图标都只开一个终端窗口）"""
    try:
        import time
        with open(_terminal_cooldown_path(), encoding="utf-8") as f:
            last = float(json.load(f).get("t", 0) or 0)
        return time.time() - last < _TERMINAL_LAUNCH_COOLDOWN
    except Exception:
        return False


def _terminal_mark_launched() -> None:
    """写入本次终端启动时间戳（失败静默——防连点是体验优化，不为它拦入口）"""
    try:
        import time
        os.makedirs(os.path.dirname(_terminal_cooldown_path()), exist_ok=True)
        with open(_terminal_cooldown_path(), "w", encoding="utf-8") as f:
            json.dump({"t": time.time()}, f)
    except Exception:
        pass


# ---- 开机自启（注册表 HKCU Run，仅冻结模式 exe 有效） ----
_AUTOSTART_NAME = "小元AI Agent"


def autostart_enabled() -> bool:
    """查询开机自启是否开启"""
    if not getattr(sys, "frozen", False):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            winreg.QueryValueEx(key, _AUTOSTART_NAME)
        return True
    except Exception:
        return False


def set_autostart(enable: bool):
    """开启/关闭开机自启（写入/删除注册表 Run 键）"""
    if not getattr(sys, "frozen", False):
        logger.info("开发模式不支持开机自启（仅 exe 发布版可用）")
        return
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
    if enable:
        winreg.SetValueEx(key, _AUTOSTART_NAME, 0, winreg.REG_SZ, sys.executable)
        logger.info("已开启开机自启: %s", sys.executable)
    else:
        try:
            winreg.DeleteValue(key, _AUTOSTART_NAME)
            logger.info("已关闭开机自启")
        except FileNotFoundError:
            pass
    winreg.CloseKey(key)


def _make_icon(status: str = "offline") -> Image.Image:
    """32x32 托盘图标（2026-11-08 定版）：小元AI 吉祥物渐变核心球
    （亮 #60a5fa → 深 #1d4ed8，同 Mascot 形象）+ 状态色外环
    （在线绿/执行黄/离线灰）——不再是纯色圆点；离线=灰球"""
    S = 32
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    ring = {"online": GREEN, "working": YELLOW, "offline": GRAY}.get(status, GRAY)
    draw.ellipse((2, 2, S - 2, S - 2), outline=ring + (255,), width=2)
    # 球体：自上而下线性渐变（离线灰）
    if status == "offline":
        top, bottom = (0x9e, 0x9e, 0x9e), (0x75, 0x75, 0x75)
    else:
        top, bottom = (0x60, 0xa5, 0xfa), (0x1d, 0x4e, 0xd8)
    cx, cy, R = S / 2, S / 2 + 1, 10
    for i in range(2 * R):
        t = i / (2 * R - 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        y = int(cy - R + i)
        half = int((R * R - (i - R) ** 2) ** 0.5)
        draw.line([(cx - half, y), (cx + half, y)], fill=(r, g, b, 255))
    # 左上高光
    draw.ellipse((cx - R + 3, cy - R + 2, cx - R + 8, cy - R + 7),
                 fill=(255, 255, 255, 90))
    return img


def _install_dialog(server_url: str, title: str = "小元AI Agent 安装") -> bool:
    """傻瓜引导：弹窗输入安装码 → 自动注册 → 返回是否成功"""
    import tkinter as tk
    from tkinter import simpledialog, messagebox

    root = tk.Tk()
    root.withdraw()
    try:
        code = simpledialog.askstring(
            title,
            "首次使用需要安装码：\n\n请到网站后台「Agent 管理」页复制安装码\n（形如 YUAN-XXXX-XXXX-XXXX）",
            parent=root,
        )
        if not code:
            root.destroy()
            return False
        from agent.main import do_install
        do_install(server_url, code.strip())
        root.destroy()
        # 2026-10-19 修复：root 已销毁仍作 parent 弹窗 → TclError 被吞，
        # 安装成功反而报「失败」；不传 parent 用独立弹窗
        try:
            messagebox.showinfo("安装成功", "本机 Agent 已注册，开始运行！\n\n图标会常驻任务栏右下角。")
        except Exception:
            pass
        return True
    except Exception as e:
        root.destroy()
        try:
            messagebox.showerror("安装失败", f"注册失败：{e}\n\n请检查网络后重试。")
        except Exception:
            pass
        return False


class AgentTray:
    """系统托盘：管理 Agent 连接状态和用户交互"""

    def __init__(self, server_url: str, agent_id: str, agent_name: str, agent_token: str = ""):
        self.server_url = server_url
        self.agent_id = agent_id
        self.agent_name = agent_name
        self.agent_token = agent_token
        self.toggles = load_toggles()
        self._icon = None
        self._running = False
        self._status = "offline"  # offline | online | working
        self._loop = None
        self._client = None
        self._restart = False  # 开关切换后触发重连
        self._update_available = None  # 云端最新版本号（发现新版后设置）
        self._update_forced = False  # min_version 安全下限触发（必须更新）
        self._update_sha256 = ""  # S1.7：云端清单 sha256（下载校验用）
        self._profile_label = None  # 本机账号归属（2026-11-08，查询成功后显示）
        self._reinstall_prompted = False  # T3 注销兜底：每次进程只弹一次重新注册
        self._panel = None  # 本地设置面板服务（2026-11-11 网页化，网站风格）

    def run(self):
        """主入口：启动托盘（阻塞主线程）"""
        _cleanup_mei_residue()  # P0 更新器自愈：启动先清上次崩溃/更新遗留
        icon = _make_icon("offline")
        self._icon = pystray.Icon(
            "yuanai_agent",
            icon,
            f"小元AI Agent - {self.agent_name}",
            menu=self._build_menu(),
        )
        self._icon.title = "小元AI Agent - 离线"

        # 启动反馈（2026-11-09）：无窗口应用双击后解压加载需几秒，此前毫无
        # 动静，用户误判「没启动」而连点致多开——托盘就绪后弹一次气泡确认
        def _notify_started():
            time.sleep(1.5)
            try:
                self._icon.notify("小元AI Agent 已启动，图标常驻任务栏右下角\n"
                                  "右键图标可开关能力、查看账号", "小元AI Agent")
            except Exception:
                pass

        threading.Thread(target=_notify_started, daemon=True).start()

        # 本地设置面板（2026-11-11 用户拍板：网页化对齐网站风格，替代老旧原生弹窗）
        try:
            from agent.panel import PanelServer
            self._panel = PanelServer(self)
            self._panel.start()
        except Exception as e:
            logger.warning("设置面板启动失败: %s", e)

        # 异步线程启动 Agent 连接
        self._running = True
        asyncio_thread = threading.Thread(target=self._start_agent_loop, daemon=True)
        asyncio_thread.start()

        # 后台线程检查更新（启动 5 秒后，此后每 6 小时一次）
        update_thread = threading.Thread(target=self._update_check_loop, daemon=True)
        update_thread.start()

        # vault 双向同步线程（Obsidian ↔ 知识星球；agent_config.json 的 vault 节未配置则跳过）
        self._vault_loop = None
        try:
            from agent.vault_sync import build_loop_from_config
            self._vault_loop = build_loop_from_config(
                str(_config_file()), str(self.agent_id), self.agent_token, self.server_url,
                status_cb=self._emit_vault_status)
            if self._vault_loop:
                threading.Thread(target=self._vault_loop.run_loop, daemon=True).start()
                logger.info("vault 同步已启动: %s", self._vault_loop.vault_dir)
        except Exception as e:
            logger.warning("vault 同步启动失败: %s", e)

        # 计划执行器线程（手机定计划、电脑执行）：轮询云端队列认领执行；
        # 技能开关用 callable 实时读托盘 toggles，切换即生效
        self._plan_loop = None
        try:
            from agent.plan_executor import PlanExecutor
            http_base = self.server_url.replace("wss://", "https://").replace("ws://", "http://")
            self._plan_loop = PlanExecutor(
                str(self.agent_id), self.agent_token or "", http_base,
                enabled_skills=lambda: [o["cap"] for o in AGENT_OPTIONS
                                        if o["cap"] and self.toggles.get(o["key"], True)])
            threading.Thread(target=self._plan_loop.run_loop, name="plan-executor",
                             daemon=True).start()
            logger.info("计划执行器已启动")
        except Exception as e:
            logger.warning("计划执行器启动失败: %s", e)

        # 托盘在主线程运行（阻塞）
        self._icon.run()

    # ==================== 自动更新 ====================

    def _update_check_loop(self):
        """周期性检查云端 version.json，发现新版时更新托盘菜单提示"""
        time.sleep(5)
        _fail_notified = False
        while self._running:
            try:
                self._check_update_once()
            except Exception as e:
                logger.warning("检查更新失败: %s", e)
                # P0 更新器自愈：检查失败不再静默（每次进程运行只提示一次，防刷屏）
                if not _fail_notified:
                    _fail_notified = True
                    try:
                        self._icon.notify(f"检查更新失败：{e}\n网络不通或服务端异常，不影响使用；"
                                          "可稍后重试或去小元AI网站重新下载", "小元AI Agent")
                    except Exception:
                        pass
            time.sleep(6 * 3600)  # 每 6 小时查一次

    def _version_base_url(self) -> str:
        base = self.server_url.replace("ws://", "http://").replace("wss://", "https://").rstrip("/")
        return base

    @staticmethod
    def _insecure_update_allowed(base: str) -> bool:
        """http 仅允许 localhost/127.0.0.1 的开发场景，且需 AGENT_ALLOW_INSECURE_UPDATE=1 显式开启"""
        if base.startswith("https://"):
            return True
        from urllib.parse import urlparse
        if urlparse(base).hostname not in ("localhost", "127.0.0.1"):
            return False
        return os.getenv("AGENT_ALLOW_INSECURE_UPDATE", "0") == "1"

    def _check_update_once(self, manual: bool = False):
        """请求云端 version.json 比对（优先比文件大小，其次比版本号）；manual=True 为用户手动触发

        S1.7：清单缺 sha256 → fail-closed 不提供更新（防旧清单绕过校验）。
        """
        import urllib.request
        url = f"{self._version_base_url()}/downloads/version.json"
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        latest = str(data.get("version", ""))
        remote_sha = str(data.get("sha256", ""))

        # 文件大小优先：更新后 exe 被替换成云端同一文件，大小一致即判定为最新
        # 2026-10-19 修复：开发态（非 frozen）sys.executable 是 python.exe——
        # 比大小必误判新版本、点「立即更新」会把 python.exe 替换成 agent exe。
        # 开发态直接跳过更新检查。
        if not getattr(sys, "frozen", False):
            return
        remote_size = data.get("size")
        has_new = False
        if remote_size:
            try:
                local_size = os.path.getsize(sys.executable)
                has_new = int(remote_size) != local_size
            except OSError:
                has_new = False
        elif latest:
            has_new = latest != AGENT_VERSION

        # fail-closed：无 sha256 的清单不提供更新（旧后端清单无法校验完整性）
        if has_new and not remote_sha:
            logger.warning("version.json 缺少 sha256，拒绝提供更新（fail-closed）")
            has_new = False
        # min_version 安全下限：当前版本低于下限时强制提示
        min_ver = str(data.get("min_version", ""))
        self._update_forced = bool(min_ver and latest and _ver_lt(AGENT_VERSION, min_ver))

        if has_new:
            self._update_available = latest or f"({remote_size})"
            self._update_sha256 = remote_sha
            try:
                # 2026-11-08 修复：update_menu() 只重估动态属性（勾选态），
                # 不增删菜单项——发现新版后「立即更新」项从未出现过。
                # menu setter 整体重建并刷新（内部调 update_menu）
                self._icon.menu = self._build_menu()
            except Exception:
                pass
            force_tip = "（安全要求，必须更新）" if self._update_forced else ""
            self._icon.notify(f"发现新版本 v{latest}{force_tip}，托盘菜单点击「立即更新」即可自动升级", "小元AI Agent")
        elif manual:
            self._icon.notify(f"已是最新版本 v{AGENT_VERSION}", "小元AI Agent")

    def _do_update(self):
        """一键更新：校验清单 sha256 → 下载并同步算哈希 → 一致才写自替换脚本"""
        import hashlib
        import urllib.request
        _cleanup_mei_residue()  # P0 更新器自愈：更新前清残留，防新包解压冲突
        new_exe = os.path.join(_config_file().parent, "yuanai-agent.new")
        bat = os.path.join(_config_file().parent, "update.bat")
        exe_path = sys.executable
        base = self._version_base_url()
        self._icon.title = "小元AI Agent - 下载更新中..."

        try:
            # S1.7-1：强制 https（http 仅 localhost 开发 + env 显式豁免）
            if not self._insecure_update_allowed(base):
                raise RuntimeError("自动更新必须走 https（本地开发可设 AGENT_ALLOW_INSECURE_UPDATE=1）")

            # S1.7-2：先取清单，sha256 缺失即中止（fail-closed）
            with urllib.request.urlopen(f"{base}/downloads/version.json", timeout=8) as resp:
                manifest = json.loads(resp.read().decode("utf-8"))
            remote_sha = str(manifest.get("sha256", "")).lower()
            if not remote_sha:
                raise RuntimeError("云端清单缺少 sha256，已拒绝更新（安全）")
            exe_url = f"{base}{manifest.get('exe', '/downloads/yuanai-agent.exe')}"

            # S1.7-3：分块下载（约 200MB）+ 同步计算 sha256
            hasher = hashlib.sha256()
            with urllib.request.urlopen(exe_url, timeout=120) as resp, open(new_exe, "wb") as out:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    hasher.update(chunk)
                    out.write(chunk)
            if hasher.hexdigest() != remote_sha:
                # 校验失败：删除临时文件，绝不写 update.bat
                os.remove(new_exe)
                raise RuntimeError("更新包校验失败（sha256 不一致），已中止")

            # 自替换脚本：等待本进程退出 → 覆盖 → 重启 → 自删
            with open(bat, "w", encoding="gbk") as f:
                f.write(
                    "@echo off\n"
                    ":retry\n"
                    "timeout /t 2 /nobreak >nul\n"
                    f'copy /y "{new_exe}" "{exe_path}" >nul 2>&1\n'
                    "if errorlevel 1 goto retry\n"
                    f'if exist "{new_exe}" del "{new_exe}"\n'
                    f'start "" "{exe_path}"\n'
                    'del "%~f0"\n'
                )
            subprocess.Popen([bat], creationflags=0x08000000, close_fds=True)
            self._running = False
            self._icon.stop()
        except Exception as e:
            logger.error("自动更新失败: %s", e)
            self._icon.title = "小元AI Agent - 更新失败"
            try:
                # P0 更新器自愈：人话报错 = 保留原失败原因（自身已人话）+
                # 可行动指引（清理临时目录/重试/重新下载）；按原因分类前缀
                reason = str(e)
                if any(k in reason for k in ("https", "sha256", "校验")):
                    tip = f"更新中止（安全）：{reason}"
                elif any(k in reason.lower() for k in ("timeout", "timed out", "urlopen", "getaddrinfo", "refused")):
                    tip = f"网络连接失败：{reason}"
                else:
                    tip = f"更新失败：{reason}（可能被杀软拦截或临时目录残留冲突）"
                self._icon.notify(
                    f"{tip}\n已自动清理临时目录残留——点「立即更新」重试；"
                    "仍失败可去小元AI网站「设置 → 本地 Agent」重新下载安装", "小元AI Agent")
            except Exception:
                pass

    # ==================== vault 同步（Obsidian ↔ 知识星球） ====================

    def _emit_vault_status(self, s: dict) -> None:
        """vault 同步状态 → 日志 + WS 上报（云端存 _agent_info 供前端徽标）"""
        logger.info("vault 同步: %s", s)
        client = getattr(self, "_client", None)
        if client:
            try:
                from yuanai_core.core.schemas import vault_sync_event
                client.send_event(vault_sync_event(s))
            except Exception:
                pass

    def _vault_enabled(self) -> bool:
        from agent.vault_sync import load_vault_config
        cfg = load_vault_config(str(_config_file()))
        return bool(cfg.get("enabled")) and bool((cfg.get("path") or "").strip())

    def restart_vault_loop(self) -> str:
        """vault 同步目录配置变化后重启循环（P3 vault 回归，2026-11-21）：
        停旧线程 → 按新配置重建 → 新线程启动；返回人话状态（供面板显示）。"""
        from agent.vault_sync import build_loop_from_config, load_vault_config
        old = self._vault_loop
        if old:
            try:
                old.stop()
            except Exception:
                pass
            self._vault_loop = None
        try:
            loop = build_loop_from_config(
                str(_config_file()), str(self.agent_id), self.agent_token, self.server_url,
                status_cb=self._emit_vault_status)
            if loop:
                self._vault_loop = loop
                threading.Thread(target=loop.run_loop, daemon=True).start()
                logger.info("vault 同步已重启: %s", loop.vault_dir)
                return f"vault 同步已开启：{loop.vault_dir}"
            cfg = load_vault_config(str(_config_file()))
            if not (cfg.get("path") or "").strip():
                return "vault 同步未开启（未设置目录）"
            return f"vault 目录无效：{cfg.get('path', '')}"
        except Exception as e:
            logger.warning("vault 同步重启失败: %s", e)
            return f"vault 同步启动失败：{str(e)[:80]}"

    # ==================== 桌宠（dsh-pet-indesktop 联动，2026-10-22） ====================

    def _on_pet_launch(self, icon, item):
        threading.Thread(target=self._pet_action, args=("launch",), daemon=True).start()

    def _on_pet_stop(self, icon, item):
        threading.Thread(target=self._pet_action, args=("stop",), daemon=True).start()

    def _on_pet_setup(self, icon, item):
        threading.Thread(target=self._pet_action, args=("setup",), daemon=True).start()

    def _on_terminal_open(self, icon, item):
        threading.Thread(target=self._smart_open_terminal, daemon=True).start()

    def _smart_open_terminal(self) -> None:
        """「打开终端」智能路由（T35 P1，2026-12-03，方案 local-entry-merge-
        2026-12 B 节）——原「终端对话」+「Claude Code 原生终端」两个入口合并
        为一个，按检测+偏好决定开哪个终端；托盘图标左键单击=菜单默认项直接
        进这里（pystray WM_LBUTTONUP 激活 default 项），桌面图标双击走
        --open-terminal 同一套路由（_standalone_smart_open_terminal）。
        - 偏好=内置终端（面板可改）→ 内置 Textual 终端，不探测 CC
        - 偏好=Claude Code → 原生 CC（未装则通知 + 引导面板一键补全）
        - 智能（默认）：CC 就绪（已装+Key 已配+插件已注册）→ 原生 CC；
          已装但缺 Key/插件 → 通知 + 面板补全卡；未装但有 Key → 通知 +
          面板一键补全；无 Key → 内置终端兜底（无凭证用户，行为不变）
        检测在点击线程跑（claude mcp list 最坏 60s），不阻塞托盘。
        防连点冷却落盘（双击托盘图标=两次激活，只开一个窗口）。"""
        try:
            if _terminal_in_cooldown():
                self._icon.notify("终端已打开（防连点，X 关掉后稍候再点）", "终端对话")
                return
            _terminal_mark_launched()
            pref = load_terminal_pref()
            if pref == "tui":
                self._terminal_action()
                return
            from agent import cc_env
            if pref == "cc":
                self._on_native_cc_open(None, None)  # 就绪→启动 / 未就绪→引导面板
                return
            claude_ok, _ = cc_env.check_claude()
            key_ok, _ = cc_env.check_key()
            if claude_ok:
                if not key_ok or not cc_env.check_mcp()[0]:
                    self._icon.notify("Claude Code 环境不完整（Key 或小元AI 插件）——"
                                      "正在打开设置面板补齐", "Claude Code")
                    self._open_panel("?ccenv")
                    return
                cc_env.launch_claude()
                return
            if key_ok:
                self._icon.notify("首次使用需要约 2 分钟装好 Claude Code 环境——"
                                  "正在打开设置面板一键补全", "Claude Code")
                self._open_panel("?ccenv")
                return
            self._terminal_action()
        except Exception as e:
            logger.warning("打开终端智能路由失败: %s", e)
            self._icon.notify(f"终端启动失败：{e}", "终端对话")

    def _terminal_action(self) -> None:
        """内置终端（三本地合一 2026-10-23 + 发布版内置 2026-11-11 +
        WT 承载 #36 2026-11-12）。防连点在 _smart_open_terminal 统一落盘
        （T35 P1）；启动细节见 _spawn_builtin_terminal。"""
        _spawn_builtin_terminal(lambda msg: self._icon.notify(msg, "终端对话"))

    def _on_native_cc_open(self, icon, item):
        """原生 Claude Code TUI（2026-11-11）：探测本机 claude CLI，新控制台
        窗口直接跑官方全屏界面——与内置 REPL 终端并存，互不干扰。
        T35 P0（2026-12-03）：未装不再只弹一句 npm 命令，改打开设置面板
        「Claude Code 环境」一键补全（约 2 分钟）"""
        try:
            from agent.cc_env import check_claude, launch_claude
            ok, _txt = check_claude()
            if not ok:
                self._icon.notify("还没装好 Claude Code 环境——正在打开设置面板，"
                                  "一键补全（约 2 分钟）", "Claude Code")
                self._open_panel("?ccenv")
                return
            launch_claude()
        except Exception as e:
            logger.warning("打开原生 Claude Code 失败: %s", e)
            self._icon.notify(f"启动失败：{e}", "Claude Code")

    def _pet_action(self, action: str) -> None:
        """桌宠菜单动作：启动/关闭/联动设置（独立线程；失败只通知不崩托盘）"""
        try:
            from agent.pet_events import launch_pet, stop_pet, setup, find_pet_exe
            if action == "launch":
                ok, msg = launch_pet()
            elif action == "stop":
                ok, msg = stop_pet()
            else:
                if not find_pet_exe():
                    self._icon.notify("未找到桌宠程序——请先安装 dsh-pet-indesktop"
                                      "（官网下载页有便携包，装到 %LOCALAPPDATA%/dsh-pet）",
                                      "桌宠联动")
                    return
                setup()
                self._icon.notify("桌宠联动已配置：重启桌宠后右键菜单「Agent 联动」勾选「小元AI」",
                                  "桌宠联动")
                return
            self._icon.notify(msg, "桌宠")
        except Exception as e:
            logger.warning("桌宠菜单动作 %s 失败: %s", action, e)
            self._icon.notify(f"桌宠操作失败：{e}", "桌宠")

    def _on_vault_toggle(self, icon, item):
        """菜单勾选开关：切换 vault 同步并持久化（下次启动生效）"""
        from agent.vault_sync import load_vault_config, save_vault_config
        cfg = load_vault_config(str(_config_file()))
        path = (cfg.get("path") or "").strip()
        if not cfg.get("enabled"):
            if not path:
                self._icon.notify("请先「设置 vault 路径」再开启同步", "vault 同步")
                return
            cfg["enabled"] = True
            self._icon.notify("vault 同步已开启（重启 Agent 生效）", "vault 同步")
        else:
            cfg["enabled"] = False
            self._icon.notify("vault 同步已关闭", "vault 同步")
        save_vault_config(str(_config_file()), cfg)

    def _on_set_vault_path(self, icon, item):
        """弹文件夹选择框设置 Obsidian vault 同步目录"""
        import tkinter as tk
        from tkinter import filedialog, messagebox
        from agent.vault_sync import load_vault_config, save_vault_config

        root = tk.Tk()
        root.withdraw()
        try:
            chosen = filedialog.askdirectory(
                title="选择 Obsidian vault 中的「知识星球」同步目录",
                parent=root)
            if not chosen:
                return
            cfg = load_vault_config(str(_config_file()))
            cfg["path"] = chosen
            save_vault_config(str(_config_file()), cfg)
            root.destroy()
            # 2026-10-19 修复：同安装弹窗——root 已销毁勿作 parent
            try:
                messagebox.showinfo("vault 同步",
                                    f"同步目录已设置：\n{chosen}\n\n重启 Agent 后生效。")
            except Exception:
                pass
        except Exception as e:
            root.destroy()
            try:
                messagebox.showerror("vault 同步", f"设置失败：{e}")
            except Exception:
                pass

    def _build_menu(self):
        def open_web():
            url = self.server_url.replace("ws://", "http://").replace("wss://", "https://").rstrip("/")
            webbrowser.open(url)

        def on_open_web(icon, item):
            open_web()

        def on_exit(icon, item):
            self._running = False
            # P0 退出清子进程：tree-kill 自己 spawn 的 claude（根治「只有重启才释放锁」）
            try:
                from agent.bridge_policy import kill_spawned_tree
                n = kill_spawned_tree()
                if n:
                    logger.info("退出时已终止 %d 个残留 Claude 子进程", n)
            except Exception:
                pass
            if self._panel:
                self._panel.stop()
            icon.stop()

        def on_reinstall(icon, item):
            # 网页化（2026-11-11）：打开设置面板重注册区（替代老旧 InputBox）
            self._open_panel("?reinstall")

        # 菜单分组（2026-11-08 优化）：标题/账号 → 能力开关 → 常用入口 →
        # 工具 → 发现新版时的更新项 → 维护项。状态走图标颜色+悬停标题，
        # 不在菜单里刷（工具调用时 working/online 高频切换，菜单会闪）
        items = [
            MenuItem("小元AI Agent", None, enabled=False),
        ]
        if self._profile_label:
            items.append(MenuItem(self._profile_label, None, enabled=False))
        items.append(TrayMenu.SEPARATOR)
        # Agent 开关（勾选 = 启用）
        for opt in AGENT_OPTIONS:
            items.append(MenuItem(
                f"启用 {opt['label']}",
                self._make_toggle_action(opt["key"]),
                checked=lambda item, k=opt["key"]: bool(self.toggles.get(k)),
            ))
        items += [
            TrayMenu.SEPARATOR,
            # 2026-11-12 用户拍板：点托盘图标（默认动作）直接开终端——X 关
            # 终端回托盘、再点图标再开，一步循环；网页对话/设置面板走菜单。
            # T35 P1（2026-12-03）：原「终端对话」+「Claude Code 原生终端」
            # 合并为一个「打开终端」智能路由（CC 就绪→原生 CC / 环境不完整
            # →面板补全 / 无凭证→内置终端兜底；默认方式在设置面板可改）
            MenuItem("打开终端", self._on_terminal_open, default=True),
            # D2 拍板：独立菜单项直达面板「Claude Code 环境」卡（扫描/一键补全）
            MenuItem("Claude Code 环境", self._on_cc_env_open),
            # 主对话入口大方向：网站/移动端 = 主对话入口，提级为「打开网站对话」
            MenuItem("打开网站对话", on_open_web),
            TrayMenu.SEPARATOR,
            MenuItem("桌宠", TrayMenu(
                MenuItem("启动桌宠", self._on_pet_launch),
                MenuItem("关闭桌宠", self._on_pet_stop),
                MenuItem("桌宠联动设置", self._on_pet_setup),
            )),
            MenuItem("打开设置面板…", self._on_panel_open),
            # vault 同步菜单下架（2026-11-09 用户拍板：知识星球非主力）——
            # 托盘菜单回调线程弹 tkinter 目录选择框无焦点不可用（选不了/
            # ✕取消不响应/切窗口消失），先隐藏入口；已配置用户的同步循环不受影响。
            # 去留待办：修复对话框（原生 Windows 目录选择器）或彻底移除，见待办清单。
            MenuItem("开机自启", self._on_autostart_toggle, checked=lambda item: autostart_enabled()),
        ]
        # 仅发现新版时出现（2026-11-08：后台 6h 自动检查，「检查更新」常显项
        # 已移除——用户拍板「有新版本了再出现」）
        if self._update_available:
            items.append(TrayMenu.SEPARATOR)
            items.append(MenuItem(f"立即更新 v{self._update_available}", self._on_update_click))
        items += [
            TrayMenu.SEPARATOR,
            MenuItem("重新注册（换安装码）", on_reinstall),
            MenuItem("退出 Agent", on_exit),
        ]
        return TrayMenu(*items)

    def _on_update_click(self, icon, item):
        """点击立即更新：后台线程执行下载+自替换"""
        threading.Thread(target=self._do_update, daemon=True).start()

    def _open_panel(self, anchor: str = "") -> None:
        """打开本地设置面板（网站风格，2026-11-11）；失败回落托盘气泡提示"""
        url = getattr(self, "_panel", None) and self._panel.url
        if url:
            try:
                webbrowser.open(url + anchor)
                return
            except Exception:
                pass
        try:
            self._icon.notify("设置面板暂不可用，请稍后重试", "小元AI Agent")
        except Exception:
            pass

    def _on_panel_open(self, icon, item):
        self._open_panel("")

    def _on_cc_env_open(self, icon, item):
        """托盘菜单「Claude Code 环境」→ 设置面板补全卡锚点（T35 P1）"""
        self._open_panel("?ccenv")

    # ==================== T3 注销/停用兜底引导（2026-11-09） ====================

    def _on_auth_rejected(self, code: str):
        """云端拒绝设备凭据（账号注销/设备解绑/冻结）→ 通知 + 打开设置面板
        引导重新注册（网页化 2026-11-11，替代自动弹 InputBox）。
        每次进程只提示一次（否则每次重连循环都弹）；注册成功后复位。"""
        if self._reinstall_prompted:
            return
        self._reinstall_prompted = True
        logger.warning("云端拒绝设备凭据（HTTP %s），引导重新注册", code)
        try:
            self._icon.notify("本机 Agent 已与账号解除关联（账号注销或设备解绑），"
                              "云端功能已停止——正在打开设置面板引导重新注册", "小元AI Agent")
        except Exception:
            pass
        self._open_panel("?reinstall")

    def _reinstall_flow(self, why: str, code: str = "") -> tuple:
        """重新注册流程（设置面板 / 注销兜底共用）：code 缺省时弹独立进程
        输入框（绕开 pystray 回调线程 tkinter 无焦点问题）→ do_install →
        换身份重启循环。返回 (ok, error)。"""
        if not code:
            code = _inputbox_ps(
                "小元AI Agent 重新注册",
                "请输入新的安装码（小元AI网站「设置 → 本地 Agent」自取，形如 YUAN-XXXX-XXXX-XXXX）：",
            )
        if not code:
            return False, "未输入安装码"  # 用户取消（兜底提示已给，等用户主动操作）
        from agent.main import do_install, load_identity
        try:
            do_install(self.server_url, code.strip())
        except Exception as e:
            logger.warning("重新注册失败（%s）: %s", why, e)
            try:
                self._icon.notify(f"注册失败：{e}\n请检查安装码与网络后重试", "小元AI Agent")
            except Exception:
                pass
            return False, f"注册失败：{str(e)[:120]}"
        identity = load_identity()
        self.agent_id = str(identity.get("agent_id") or self.agent_id)
        self.agent_token = identity.get("agent_secret", "") or self.agent_token
        self._reinstall_prompted = False  # 注册成功：允许未来再次提示
        logger.info("身份已更新（%s），重启全部 Agent 循环", why)
        try:
            self._icon.notify("注册成功，正在重新连接云端…", "小元AI Agent")
        except Exception:
            pass
        # 2026-10-19 修复：plan/vault 循环线程持旧 secret，软重连只换 WS——
        # 循环持续 401 直到重启进程。身份变更走整循环重建
        self._restart_loops()
        return True, ""

    def _on_autostart_toggle(self, icon, item):
        """切换开机自启（exe 发布版有效）"""
        enabled = autostart_enabled()
        set_autostart(not enabled)

    def _make_toggle_action(self, key: str):
        """生成开关切换回调：翻转 → 持久化 → 重连生效"""
        def on_toggle(icon, item):
            self.toggles[key] = not self.toggles.get(key, True)
            save_toggles(self.toggles)
            logger.info("Agent 开关变化: %s = %s", key, self.toggles[key])
            self._trigger_restart()
        return on_toggle

    def _restart_loops(self):
        """身份变更后重建全部循环：停 plan/vault 线程 + 触发 WS 主循环重建"""
        self._trigger_restart()
        for attr in ("_plan_loop", "_vault_loop"):
            loop_obj = getattr(self, attr, None)
            if loop_obj and hasattr(loop_obj, "stop"):
                try:
                    loop_obj.stop()
                except Exception:
                    pass
            setattr(self, attr, None)

    def _trigger_restart(self):
        """触发 Agent 重连（新 capabilities/开关立即生效）"""
        self._restart = True
        if self._client:
            try:
                future = asyncio.run_coroutine_threadsafe(self._client.disconnect(), self._loop)
                future.result(timeout=5)
            except Exception:
                pass

    def _start_agent_loop(self):
        """在独立线程中运行 asyncio 事件循环"""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._agent_main())
        except Exception as e:
            logger.error("Agent 主循环异常: %s", e)
        finally:
            self._loop.close()

    async def _agent_main(self):
        """Agent 主逻辑：连接、重连、状态更新（二合一：统筹 + Claude 分支）"""
        from agent.ws_client import AgentWSClient
        from agent.orchestrator import Orchestrator
        from agent.claude_bridge import ClaudeBridgeHandler

        while self._running:
            self._restart = False
            try:
                # 按开关过滤：enabled_skills 决定委派工具与 capabilities
                enabled_skills = [
                    o["cap"] for o in AGENT_OPTIONS
                    if o["cap"] and self.toggles.get(o["key"], True)
                ]
                orchestrator = Orchestrator(
                    enabled_skills=enabled_skills,
                    enable_claude=bool(self.toggles.get("claude", True)),
                )
                # 2026-10-19 修复：补传 server_url/agent_id/token——
                # 此前【记住】记忆写入因 _server_url 为空永远 no-op
                claude_handler = ClaudeBridgeHandler(server_url=self.server_url,
                                                     agent_id=str(self.agent_id),
                                                     agent_token=self.agent_token)

                # 三路分派：mode=claude → Claude 桥接；@指定子智能体 → 直接调
                # 对应 skill Agent（确定性路由，跳过统筹 LLM）；其余 → 统筹。
                # 与命令行模式共用 agent/route.py（2026-10-21 清洁8）；
                # claude 开关实时读托盘 toggles，关闭时回统筹并如实说明
                from agent.route import make_route
                route = make_route(orchestrator, claude_handler,
                                   claude_enabled=lambda: self.toggles.get("claude", True))

                # T30 P2-10 C4（2026-12-01）：声明 cloud_intent_v1 → 云端
                # 才为本端生成第一跳意图决策（本地 orchestrator 消费转型）
                from yuanai_core.pure.intent_router import AGENT_FEATURE_CLOUD_INTENT
                self._client = AgentWSClient(
                    server_url=self.server_url,
                    agent_id=self.agent_id,
                    agent_name=self.agent_name,
                    capabilities=enabled_skills,
                    agent_token=self.agent_token,
                    features=[AGENT_FEATURE_CLOUD_INTENT],
                )
                self._client.on_chat_request(route)
                # B1-12 停止联动：云端 stop 事件 → 终止该请求的脚本子进程
                self._client.on_stop_request(lambda rid: orchestrator.cancel_request(rid))
                # T36（2026-12-04）：斜杠命令清单（同 main.py 口径，路径不出网）
                from agent.bridge_interaction import command_entries
                from agent.cc_workspace import resolve_project_dir
                self._client.on_list_commands(lambda: [
                    {"name": c["name"], "description": c["description"]}
                    for c in command_entries(resolve_project_dir())
                ])
                # T56（2026-12-09）：项目工作台（同 main.py 口径）
                from agent.cc_workspace import handle_project_request
                self._client.on_project_request(handle_project_request)
                # T3 注销兜底：凭据被拒（注销/解绑/冻结）→ 通知 + 引导重新注册
                self._client.on_auth_rejected(self._on_auth_rejected)
                orchestrator._on_activity = lambda ev: self._set_status("working") or (
                    self._client and self._client.send_activity(ev)
                )
                orchestrator._on_event = lambda ev: self._client.send_event(ev) if self._client else None
                claude_handler._ws_send = self._client.send_event

                self._set_status("online")
                self._fetch_profile()  # 本机账号归属（2026-11-08，后台线程查询）
                await self._client.connect()
            except Exception as e:
                logger.error("Agent 连接异常: %s", e)

            if self._running and not self._restart:
                self._set_status("offline")
                await asyncio.sleep(5)

    def _set_status(self, status: str):
        self._status = status
        labels = {"online": "在线", "working": "执行中", "offline": "离线"}
        if self._icon:
            try:
                # 2026-11-08：图标=吉祥物渐变球+状态色外环（离线灰/在线绿/执行黄）
                self._icon.icon = _make_icon(status)
                self._icon.title = f"小元AI Agent - {labels.get(status, status)}"
            except Exception:
                pass

    def _fetch_profile(self):
        """本机账号归属（2026-11-08）：设备凭据查云端绑定用户，托盘菜单显示。
        失败静默（菜单不显示账号行，不影响主链路）"""
        def _do():
            try:
                import urllib.request
                http_base = self._version_base_url()
                req = urllib.request.Request(
                    f"{http_base}/api/v1/agent/my-profile",
                    headers={"X-Agent-Id": str(self.agent_id),
                             "X-Agent-Secret": str(self.agent_token)})
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if data.get("bound"):
                    u = data.get("user") or {}
                    self._profile_label = f"账号：{u.get('display_name') or u.get('username')}"
                else:
                    self._profile_label = "账号：未绑定（后台「Agent 管理」可绑定）"
                # menu setter 整体重建（update_menu 不增删菜单项，2026-11-08）
                self._icon.menu = self._build_menu()
            except Exception:
                logger.warning("获取账号信息失败（菜单不显示账号行）")
        threading.Thread(target=_do, daemon=True).start()


# ==================== T35 P1 桌面图标直达终端（2026-12-03） ====================

def _spawn_builtin_terminal(notify) -> None:
    """内置终端启动（冻结/源码两形态共用，托盘与 --open-terminal 第二实例
    同一条路）：冻结 exe 启动自身 --run-terminal 子进程（自建控制台，#13 已补
    VT 处理全功能；#41 优先 WT 标签页承载——--run-terminal 感知到管道直接复用
    宿主）；源码树运行优先开 Windows Terminal 标签页，未装 WT 回落到新控制台
    窗口。失败走 notify（托盘=气泡，第二实例=MessageBox）"""
    try:
        if getattr(sys, "frozen", False):
            # 发布版内置终端：--no-agent 跳过内嵌 Agent（托盘进程已持云端
            # 连接，再拉同身份双连互踢）
            cmd = [sys.executable, "--run-terminal", "--no-agent"]
            if not _open_in_windows_terminal(cmd, cwd=os.path.dirname(sys.executable)):
                subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
            return
        from agent.terminal import find_terminal_launcher
        launcher = find_terminal_launcher()
        if not launcher:
            notify("未找到 Python 环境，无法启动终端对话")
            return
        python_exe, root = launcher
        cmd = [python_exe, "-m", "agent.terminal"]
        if not _open_in_windows_terminal(cmd, cwd=root):
            kwargs = {}
            if os.name == "nt":
                kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
            else:
                kwargs["start_new_session"] = True
            subprocess.Popen(cmd, cwd=root,
                             stdin=subprocess.DEVNULL, **kwargs)
    except Exception as e:
        logger.warning("打开内置终端失败: %s", e)
        notify(f"终端启动失败：{e}")


def _msgbox(text: str, title: str) -> None:
    """前台 MessageBox（无托盘气泡场景的可见通知——与 _notify_already_running
    同口径，T35 P1 抽成通用件）"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)  # MB_ICONINFORMATION
    except Exception:
        pass


def _open_tray_panel(anchor: str = "") -> None:
    """打开常驻托盘实例的本地设置面板（URL 由托盘实例落盘 panel_url.json）——
    供 --open-terminal 第二实例等无托盘上下文场景引导补全；读不到则开网站"""
    try:
        p = os.path.join(os.path.dirname(_config_file()), "panel_url.json")
        with open(p, encoding="utf-8") as f:
            url = json.load(f).get("url") or ""
        if url:
            webbrowser.open(url + anchor)
            return
    except Exception:
        pass
    webbrowser.open("https://cjyuanai.cn")


def _standalone_smart_open_terminal() -> None:
    """桌面图标 --open-terminal 第二实例（T35 P1，2026-12-03）：与托盘
    _smart_open_terminal 同一套智能路由，但无托盘实例——通知走 MessageBox、
    引导面板走 panel_url.json。防连点同落盘时间戳（双击桌面图标=两次启动，
    只开一个窗口；冷却期内静默退出，不弹窗）"""
    if _terminal_in_cooldown():
        return
    _terminal_mark_launched()
    try:
        pref = load_terminal_pref()
        from agent import cc_env
        if pref == "tui":
            _spawn_builtin_terminal(lambda msg: _msgbox(msg, "小元AI Agent"))
            return
        if pref == "cc":
            if cc_env.check_claude()[0]:
                cc_env.launch_claude()
            else:
                _msgbox("还没装好 Claude Code 环境——正在打开设置面板，"
                        "一键补全（约 2 分钟）", "Claude Code")
                _open_tray_panel("?ccenv")
            return
        claude_ok, _ = cc_env.check_claude()
        key_ok, _ = cc_env.check_key()
        if claude_ok:
            if not key_ok or not cc_env.check_mcp()[0]:
                _msgbox("Claude Code 环境不完整（Key 或小元AI 插件）——"
                        "正在打开设置面板补齐", "Claude Code")
                _open_tray_panel("?ccenv")
                return
            cc_env.launch_claude()
            return
        if key_ok:
            _msgbox("首次使用需要约 2 分钟装好 Claude Code 环境——"
                    "正在打开设置面板一键补全", "Claude Code")
            _open_tray_panel("?ccenv")
            return
        _spawn_builtin_terminal(lambda msg: _msgbox(msg, "小元AI Agent"))
    except Exception as e:
        logger.warning("桌面图标打开终端失败: %s", e)
        _msgbox(f"终端启动失败：{e}", "小元AI Agent")


def _ensure_tray_running() -> None:
    """托盘没在跑时由 --open-terminal 实例顺手拉起常驻托盘（T35 P1）——
    双击桌面图标=直接进终端+托盘兜底常驻，一个图标两个保证。父进程持锁退出
    后内核自动释放互斥体，托盘子进程自己等锁接管"""
    try:
        handle, is_dup = _acquire_single_instance(wait_s=0.1)
        if not is_dup and handle:
            subprocess.Popen([sys.executable], stdin=subprocess.DEVNULL)
    except Exception:
        pass


def _refresh_desktop_shortcut() -> None:
    """桌面快捷方式自愈（T35 P1，2026-12-03）：把「小元AI Agent」桌面图标
    参数补成 --open-terminal——老安装的快捷方式无参数（双击只弹「已经在运行
    了」或直接起托盘），新 exe 每次启动静默改写，双击图标即直达终端。
    仅冻结模式；后台线程跑不拖启动"""
    if not getattr(sys, "frozen", False):
        return

    def _do():
        try:
            import agent.bootstrap as _b
            lnk_name = _b.EXE_NAME.replace(".exe", "") + ".lnk"
            ps = ("$ws = New-Object -ComObject WScript.Shell; "
                  "$lnk = [System.IO.Path]::Combine([Environment]::GetFolderPath('Desktop'), '"
                  + lnk_name + "'); "
                  "if (Test-Path $lnk) { $s = $ws.CreateShortcut($lnk); "
                  "if ($s.Arguments -ne '--open-terminal') { "
                  "$s.Arguments = '--open-terminal'; $s.Save() } }")
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                            "-Command", ps], timeout=30, capture_output=True)
        except Exception:
            pass

    threading.Thread(target=_do, daemon=True).start()


def main():
    # 冻结+窗口模式：无控制台，sys.stdout/stderr 为 None → 日志写入崩溃。
    # 启动最早阶段先把它们指向空设备（log 文件仍正常写入）
    if getattr(sys, "frozen", False):
        for _name in ("stdout", "stderr"):
            if getattr(sys, _name) is None:
                setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))

    # 冻结模式脚本执行入口：分析/采集脚本子进程复用本 exe（自包含，无需系统 Python）
    # S5.1（L1）：白名单校验（_MEIPASS 解包目录里的内置脚本目录）——
    # 防 exe 被拿来执行任意本地 Python 文件
    if getattr(sys, "frozen", False) and len(sys.argv) >= 3 and sys.argv[1] == "--run-script":
        _script_path = sys.argv[2]
        _root = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        if not _run_script_allowed(_script_path, _root):
            print(f"拒绝执行越界脚本: {_script_path}", file=sys.stderr)
            sys.exit(2)
        sys.argv = [sys.argv[0]] + sys.argv[3:]
        with open(_script_path, encoding="utf-8") as _f:
            exec(compile(_f.read(), _script_path, "exec"), {"__name__": "__main__", "__file__": _script_path})
        sys.exit(0)

    # 发布版内置终端（2026-11-11）：托盘「终端对话」以 --run-terminal 拉起本
    # exe 子进程——窗口化程序 AllocConsole 自建控制台跑内置 agent.terminal REPL。
    # 位置必须在单实例保护之前（终端子进程与托盘实例共存是常态，不得被互斥体拦）
    if "--run-terminal" in sys.argv:
        sys.argv = [a for a in sys.argv if a != "--run-terminal"]
        sys.exit(_run_terminal_mode())

    # 小元AI 本地 MCP 服务器（T13 分发形态，2026-11-15）：CC 终端以
    # claude mcp add 拉起本 exe --run-mcp 子进程（stdio JSON-RPC）——安装包
    # 用户零源码即可接入。位置同 --run-terminal：单实例保护之前（MCP 子进程
    # 与托盘实例共存是常态）。stdio 强制挂回宿主管道：main 开头把 stdout 指
    # 向 devnull（windowed 引导器置空），但 CC 传入的 STD 句柄有效——
    # 幂等检查会误跳过，必须 force
    if "--run-mcp" in sys.argv:
        sys.argv = [a for a in sys.argv if a != "--run-mcp"]
        _attach_host_stdio(force=True)
        from agent.mcp_server import build_server
        build_server().run()  # stdio 阻塞循环（管道关闭/进程退出才返回）
        sys.exit(0)

    # 桌面图标直达终端（T35 P1，2026-12-03）：exe --open-terminal 直接智能
    # 路由开终端后退出——双击桌面「小元AI Agent」图标即进终端（托盘常驻实例
    # 继续后台运行；没在跑则顺手拉起）。位置在单实例保护之前（点图标开终端
    # 是常态，不得被互斥体拦成「已经在运行了」弹窗）
    if "--open-terminal" in sys.argv:
        sys.argv = [a for a in sys.argv if a != "--open-terminal"]
        _standalone_smart_open_terminal()
        _ensure_tray_running()
        sys.exit(0)

    # 首启安装引导（安装包化 2026-10-16）：exe 非安装位置双击 → 引导安装
    # （选目录 + 桌面快捷方式 + 旧数据迁移），装完启动新副本；已安装则跳过
    if getattr(sys, "frozen", False) and len(sys.argv) < 2:
        from utils.data_path import is_frozen_in_install_dir
        if not is_frozen_in_install_dir():
            from agent.bootstrap import run_install_bootstrap
            run_install_bootstrap()  # 内部处理完会启动新副本并 sys.exit(0)
            sys.exit(0)

    # 单实例保护（2026-11-09 多开根治）：第二实例弹提示即退。位置必须在
    # --run-script 分支（脚本子进程复用本 exe，不得被拦）与安装引导之后
    # （引导进程不持锁，安装副本首启零竞争）
    global _SINGLE_INSTANCE_HANDLE
    _mutex_handle, _is_dup = _acquire_single_instance()
    if _is_dup:
        _notify_already_running()
        sys.exit(0)
    _SINGLE_INSTANCE_HANDLE = _mutex_handle

    # 桌面快捷方式自愈（T35 P1）：老安装的快捷方式补 --open-terminal 参数
    _refresh_desktop_shortcut()

    import argparse

    p = argparse.ArgumentParser(description="小元AI 本地 Agent（托盘模式）")
    # 2026-11-08 修复：默认值写死 wss://cjyuanai.cn 会顶掉身份文件里的
    # server_url（本地联调 ws://localhost:8000 被覆盖 → 拿本地设备号去连
    # 生产 403）——default=None 走身份文件，仅显式传参时覆盖
    p.add_argument("--server-url", default=None, help="云端 WebSocket 地址（默认读身份文件）")
    p.add_argument("--agent-id", default=None, help="Agent 唯一标识")
    p.add_argument("--agent-name", default="小元AI Agent", help="Agent 显示名称")
    p.add_argument("--agent-token", default=os.environ.get("AGENT_TOKEN", ""), help="Agent 认证 JWT token")
    args = p.parse_args()

    # 文件日志（窗口模式下控制台不可见，靠 data/logs/agent_tray.log 排障）
    _handlers = [logging.StreamHandler()]
    if getattr(sys, "frozen", False):
        _log_dir = os.path.join(os.path.dirname(_config_file()), "logs")
        os.makedirs(_log_dir, exist_ok=True)
        _handlers.append(logging.FileHandler(os.path.join(_log_dir, "agent_tray.log"), encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=_handlers,
    )
    logging.getLogger("websockets").setLevel(logging.WARNING)

    # 傻瓜引导（T2 2026-11-06 + 安装器 2026-11-07）：无身份时按优先级静默注册
    # ① install_code.txt（安装器/引导程序写入）② exe 文件名内嵌码
    # ③ 输码弹窗兜底——零输码零弹窗；注册失败/取消则退出
    from agent.main import (load_identity, install_code_from_exe_name,
                            install_code_from_file, clear_install_code_file,
                            register_device)
    identity = load_identity()
    # 2026-11-08 修复：身份文件优先（与 CLI 口径一致），显式传参才覆盖——
    # 注册与连接共用该值（此前 argparse 默认值写死生产地址，本地联调身份被顶掉）
    server_url = args.server_url or identity.get("server_url") or "wss://cjyuanai.cn"
    if not identity.get("agent_id") or not identity.get("agent_secret"):
        code = install_code_from_file() or install_code_from_exe_name()
        if code:
            try:
                register_device(server_url, code)
                clear_install_code_file()  # 码一次消费，注册成功即清
                identity = load_identity()
                logger.info("已自动注册（安装码 %s）", code[:8] + "***")
                try:
                    import tkinter.messagebox as _mb
                    _mb.showinfo("注册成功", "本机 Agent 已自动注册并开始运行！\n\n图标会常驻任务栏右下角。")
                except Exception:
                    pass
            except Exception as e:
                logger.warning("静默注册失败（转弹窗兜底）: %s", str(e)[:120])
        if not identity.get("agent_id") or not identity.get("agent_secret"):
            if not _install_dialog(server_url):
                logger.info("用户取消安装，进程退出")
                sys.exit(0)
            identity = load_identity()

    agent_id = args.agent_id or str(identity.get("agent_id") or "1")
    agent_token = args.agent_token or identity.get("agent_secret", "") or ""

    logger.info("启动托盘模式: server=%s agent=%s", server_url, agent_id)

    tray = AgentTray(server_url, agent_id, args.agent_name, agent_token)
    tray.run()


if __name__ == "__main__":
    main()
