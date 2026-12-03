# -*- coding: utf-8 -*-
"""Claude Code 环境自部署（T35 P0，2026-12-03 用户愿景第一步「先开个好头」）。

愿景底座：智能体进入系统后**检测环境并自行补全**——Node / npm / Git /
Claude Code / 小元AI MCP / DeepSeek 凭证五层独立 check-then-act，幂等可
重跑。将来换系统（含机器人 OS）只换「安装命令层」，检测与流程层不动。

逻辑源（吸收用户 demo，不自研重复）：用户桌面 ClaudeCode-Deploy.py 五步
一键部署 + 补 demo 缺失的「小元AI MCP 注册」环节（协议入口 tray.py
`--run-mcp` 已存在）。两处修正（2026-12-03 实测镜像验证）：
- demo 的 PowerShell 下载安装 → 本模块 urllib 下载 + 进程直跑（纯
  stdlib、可测试、无 shell 引号地狱）；
- Git 安装包解析走 CNPM binary API 的版本目录 JSON（demo 的
  「索引页正则挑 exe」在当前镜像索引结构下取不到包）。

国内镜像纪律（CLAUDE.md #2）：下载一律国内镜像——Node/Git 走 npmmirror
（2026-12-03 curl 实测可达：node MSI 31MB / git exe 75MB），npm registry
钉 npmmirror；winget 只作兜底。

安全纪律：key 只走调用方进程内存 → setx 本机用户环境变量，不落日志不落
文件不回传云端；日志脱敏只显示 sk- 前 4 位（mask_text）。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

NPM_MIRROR = "https://registry.npmmirror.com"
NODE_MIRROR = "https://npmmirror.com/mirrors/node"
GIT_BINARY_API = "https://registry.npmmirror.com/-/binary/git-for-windows"
DS_API = "https://api.deepseek.com/v1/chat/completions"
DS_CONSOLE = "https://platform.deepseek.com/api_keys"

DEFAULT_MAIN_MODEL = "deepseek-v4-pro[1m]"
DEFAULT_HAIKU_MODEL = "deepseek-v4-flash"

# 模型名白名单（D4 拍板：面板可改默认值，形状必须合法防注入 setx 值）
MODEL_RE = re.compile(r"^[A-Za-z0-9\[\]\._:\-]{1,64}$")

# 11 个白名单环境变量（demo 同款模板）：key 经 .format 注入后直走 setx，
# 绝不进日志（面板层再统一 mask_text 兜底）
ENV_TEMPLATE = [
    ("ANTHROPIC_BASE_URL", "https://api.deepseek.com/anthropic"),
    ("ANTHROPIC_AUTH_TOKEN", "{api_key}"),
    ("ANTHROPIC_MODEL", "{main}"),
    ("ANTHROPIC_DEFAULT_OPUS_MODEL", "{main}"),
    ("ANTHROPIC_DEFAULT_SONNET_MODEL", "{main}"),
    ("ANTHROPIC_DEFAULT_HAIKU_MODEL", "{haiku}"),
    ("ANTHROPIC_SMALL_FAST_MODEL", "{haiku}"),
    ("CLAUDE_CODE_SUBAGENT_MODEL", "{haiku}"),
    ("CLAUDE_CODE_EFFORT_LEVEL", "max"),
    ("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1"),
    ("API_TIMEOUT_MS", "600000"),
]
ENV_NAMES = [name for name, _ in ENV_TEMPLATE]

_SK_RE = re.compile(r"sk-[A-Za-z0-9_\-]{4,}")
_GIT_VER_DIR_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?\.windows\.(\d+)/$")
_TIMEOUT_CMD = 60       # 普通命令
_TIMEOUT_INSTALL = 600  # 安装类长命令（msiexec/npm -g 都要几分钟）
_PROGRESS_EVERY = 8 * 1024 * 1024  # 下载进度每 8MB 报一次

_NODE_DIRS = (r"C:\Program Files\nodejs", r"C:\Program Files (x86)\nodejs",
              os.path.expandvars(r"%LOCALAPPDATA%\Programs\nodejs"))
_GIT_DIRS = (r"C:\Program Files\Git\cmd", r"C:\Program Files (x86)\Git\cmd",
             os.path.expandvars(r"%LOCALAPPDATA%\Programs\Git\cmd"))
_NPM_GLOBAL_DIR = os.path.expandvars(r"%APPDATA%\npm")


def mask_text(text):
    """日志脱敏：sk- 开头的 token 只留前 4 位（如 sk-a****）。安全纪律兜底。"""
    return _SK_RE.sub(lambda m: m.group(0)[:4] + "****", str(text))


# ==================== 命令执行层 ====================

def _no_window_flag():
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _quote(a):
    """cmd 行引用：含空白/特殊符/非 ASCII 一律加引号（中文路径安全）"""
    if not a:
        return '""'
    if re.search(r'[\s"&|<>^()%!]', a) or not a.isascii():
        return '"' + a.replace('"', '\\"') + '"'
    return a


def _join_args(args):
    return " ".join(_quote(a) for a in args)


def _run(args, timeout=_TIMEOUT_CMD, cwd=None):
    """list 形态跑命令（无 shell）。Windows：隐藏窗口；.cmd/.bat 自动包
    cmd /s /c（npm/claude 全局 shim 是 .cmd，CreateProcess 直跑不了）。
    返回 (code, stdout, stderr)；超时/启动失败归入 stderr。"""
    if os.name == "nt":
        prog = args[0]
        resolved = prog if os.path.isabs(prog) else shutil.which(prog)
        if resolved and resolved.lower().endswith((".cmd", ".bat")):
            args = [os.environ.get("COMSPEC", "cmd.exe"), "/s", "/c",
                    _join_args(args)]
    try:
        # 显式 UTF-8 解码：node/claude 输出是 UTF-8，text=True 用系统
        # GBK 解码会崩 reader 线程（中文 Windows 实测 0xa6 非法字节）并
        # 造成误判（如 claude mcp list 输出被吞 → 已注册报未注册）
        p = subprocess.run(args, capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           timeout=timeout, cwd=cwd,
                           creationflags=_no_window_flag())
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return -1, "", "命令超时（{} 秒）".format(timeout)
    except OSError as e:
        return -1, "", str(e)


def _find(*names, extra_dirs=()):
    """PATH 解析（shutil.which）+ 常见安装目录兜底（刚装完 PATH 未刷新的场景）"""
    for name in names:
        p = shutil.which(name)
        if p:
            return p
    for d in extra_dirs:
        for name in names:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
    return ""


def find_node():
    return _find("node", "node.exe", extra_dirs=_NODE_DIRS)


def find_npm():
    return _find("npm", "npm.cmd", extra_dirs=_NODE_DIRS)


def find_git():
    return _find("git", "git.exe", extra_dirs=_GIT_DIRS)


def find_claude():
    return _find("claude", "claude.cmd", extra_dirs=(_NPM_GLOBAL_DIR,))


def refresh_path():
    """安装器写入的 PATH 只对新进程生效——从注册表重读用户+系统 PATH 合并进
    当前进程，让「一键补全」同会话继续跑（node/npm/claude 立刻可解析）。
    读不到/非 Windows 静默跳过（检测层自会兜底报缺）。"""
    if os.name != "nt":
        return
    merged = os.environ.get("PATH", "")
    for hive in ("HKCU\\Environment",
                 "HKLM\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment"):
        code, out, _ = _run(["reg", "query", hive, "/v", "Path"], timeout=15)
        if code != 0:
            continue
        m = re.search(r"\bREG_(?:EXPAND_)?SZ\b\s*(.*)$", out, re.M)
        if m:
            v = os.path.expandvars(m.group(1).strip())
            if v and v not in merged:
                merged = v + ";" + merged
    os.environ["PATH"] = merged


# ==================== 检测层（只读，无网络） ====================

def check_node():
    """Node.js ≥18 才够 CC 用（demo 同口径）"""
    exe = find_node()
    if not exe:
        return False, "未安装"
    code, out, _ = _run([exe, "--version"], timeout=15)
    if code != 0:
        return False, "运行失败"
    m = re.search(r"v?(\d+)", out)
    if not m:
        return False, out
    return (int(m.group(1)) >= 18, out)


def check_npm():
    cmd = find_npm()
    if not cmd:
        return False, "未找到"
    code, out, _ = _run([cmd, "--version"], timeout=30)
    return (code == 0, out if code == 0 else "运行失败")


def check_git():
    exe = find_git()
    if not exe:
        return False, "未安装"
    code, out, _ = _run([exe, "--version"], timeout=15)
    if code != 0:
        return False, "运行失败"
    m = re.search(r"(\d+(\.\d+)+)", out)
    return (True, m.group(1) if m else out)


def check_claude():
    cmd = find_claude()
    if not cmd:
        return False, "未安装"
    code, out, _ = _run([cmd, "--version"], timeout=_TIMEOUT_CMD)
    return (code == 0, out if code == 0 else (out or "运行失败"))


def check_mcp():
    """claude mcp list 里是否已有 xiaoyuan（CC 未装直接判否）"""
    cmd = find_claude()
    if not cmd:
        return False, "Claude Code 未安装"
    code, out, _ = _run([cmd, "mcp", "list"], timeout=_TIMEOUT_CMD)
    if code != 0:
        return False, "查询失败（先在终端跑一次 claude 完成首次登录？）"
    ok = any(re.match(r"^\s*xiaoyuan\b", ln) for ln in out.splitlines())
    return (ok, "已注册" if ok else "未注册")


def check_key():
    """本机环境变量里有没有 ANTHROPIC_AUTH_TOKEN（只报存在性 + 前 4 位）"""
    token = os.environ.get("ANTHROPIC_AUTH_TOKEN") or ""
    if token:
        return True, mask_text(token)
    return False, "未配置"


def current_models():
    return {"main": os.environ.get("ANTHROPIC_MODEL") or "",
            "haiku": os.environ.get("ANTHROPIC_DEFAULT_HAIKU_MODEL") or ""}


def scan():
    """全量扫描（只读无网络）。npm 依赖 Node：Node 缺时 npm 报「随 Node 一起
    补全」不误报；MCP 同理挂在 Claude Code 上。"""
    node_ok, node_txt = check_node()
    if node_ok:
        npm_ok, npm_txt = check_npm()
    else:
        npm_ok, npm_txt = False, "随 Node 一起补全"
    git_ok, git_txt = check_git()
    cc_ok, cc_txt = check_claude()
    mcp_ok, mcp_txt = check_mcp()
    key_ok, key_txt = check_key()
    return {
        "node": {"ok": node_ok, "text": node_txt},
        "npm": {"ok": npm_ok, "text": npm_txt, "pending": not node_ok},
        "git": {"ok": git_ok, "text": git_txt},
        "claude": {"ok": cc_ok, "text": cc_txt},
        "mcp": {"ok": mcp_ok, "text": mcp_txt, "pending": not cc_ok},
        "key": {"ok": key_ok, "text": key_txt},
        "models": current_models(),
    }


# ==================== 网络层（镜像下载，纪律 #2） ====================

def _url_fetch(url, timeout=30):
    """GET 返回文本；失败 None（不抛——调用方兜底换下一策略）"""
    try:
        req = urllib.request.Request(url,
                                     headers={"User-Agent": "XiaoYuanAI-Agent/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:
        return None


def _download(url, dest, timeout=300, on_progress=None):
    """流式下载（失败返回 False）；on_progress(done, total)"""
    try:
        req = urllib.request.Request(url,
                                     headers={"User-Agent": "XiaoYuanAI-Agent/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
        return True
    except Exception:
        return False


def _node_msi_name(index_text):
    m = re.search(r"node-v22\.[0-9.]+-x64\.msi", index_text or "")
    return m.group(0) if m else ""


def _git_installer_url():
    """Git for Windows 镜像最新版安装包 URL。镜像索引是 CNPM binary API 的
    JSON（版本目录 + 目录内文件名），不是 demo 假设的扁平 exe 列表——
    2026-12-03 curl 实测修正。返回 (url, name) 或 ("", "")。"""
    idx = _url_fetch(GIT_BINARY_API + "/")
    if not idx:
        return "", ""
    try:
        entries = json.loads(idx)
    except ValueError:
        return "", ""
    vers = []
    for e in entries:
        m = _GIT_VER_DIR_RE.match(e.get("name") or "")
        if m:
            vers.append((tuple(int(x) if x else 0 for x in m.groups()), m.group(0)))
    if not vers:
        return "", ""
    vers.sort()
    ver_dir = vers[-1][1]
    listing = _url_fetch(GIT_BINARY_API + "/" + ver_dir)
    if not listing:
        return "", ""
    try:
        names = [e.get("name") or "" for e in json.loads(listing)]
    except ValueError:
        return "", ""
    name = next((n for n in names if re.search(r"Git-.*-64-bit\.exe$", n)), "")
    if not name:
        return "", ""
    return GIT_BINARY_API + "/" + ver_dir + name, name


# ==================== 凭证层 ====================

def verify_key(key, timeout=20):
    """DeepSeek 原生 API 最小请求验证（demo 同款）；key 只进内存不进任何落点。
    返回 (valid, reason)。"""
    try:
        data = json.dumps({"model": "deepseek-chat",
                           "messages": [{"role": "user", "content": "hi"}],
                           "max_tokens": 4}).encode("utf-8")
        req = urllib.request.Request(DS_API, data=data, headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read()
        return True, ""
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "Key 无效（401 未授权）"
        return False, "验证失败（HTTP {}）".format(e.code)
    except Exception as e:
        return False, "验证失败：{} {}".format(type(e).__name__, str(e)[:80])


def _setx(name, value):
    code, _, _ = _run(["setx", name, value], timeout=30)
    return code == 0


def write_env(key, main=None, haiku=None):
    """写 11 个白名单环境变量（setx 本机用户级注册表 + 当前进程 env）。
    返回写入条数。"""
    main = main or DEFAULT_MAIN_MODEL
    haiku = haiku or DEFAULT_HAIKU_MODEL
    n = 0
    for name, tpl in ENV_TEMPLATE:
        value = tpl.format(api_key=key, main=main, haiku=haiku)
        if _setx(name, value):
            os.environ[name] = value
            n += 1
    return n


def clear_env():
    """清除白名单环境变量（reg delete 用户级；删不掉回落 setx 空串）"""
    for name in ENV_NAMES:
        code, _, _ = _run(["reg", "delete", "HKCU\\Environment",
                           "/v", name, "/f"], timeout=30)
        if code != 0:
            _setx(name, "")
        os.environ.pop(name, None)


# ==================== 补全层（check-then-act，幂等） ====================

def install_node(on_log=None):
    """npmmirror MSI 静默装（先探测镜像可达——纪律 #2），winget 兜底。
    返回 (ok, text)。"""
    if os.name != "nt":
        return False, "当前版本仅支持 Windows 自动补全"

    def log(m):
        if on_log:
            on_log(m)

    idx = _url_fetch(NODE_MIRROR + "/latest-v22.x/SHASUMS256.txt")
    name = _node_msi_name(idx) if idx else ""
    if name:
        url = NODE_MIRROR + "/latest-v22.x/" + name
        tmp = os.path.join(tempfile.gettempdir(), "node_installer.msi")
        last = [0]

        def prog(done, total):
            if done - last[0] >= _PROGRESS_EVERY:
                last[0] = done
                log("正在下载 Node.js 安装包…（{} MB）".format(done // (1 << 20)))

        log("正在下载 Node.js 安装包（约 31 MB，国内镜像）…")
        if _download(url, tmp, on_progress=prog):
            log("下载完成，静默安装中（如弹出系统确认框请点「是」）…")
            code, _, _ = _run(["msiexec", "/i", tmp, "/quiet", "/norestart"],
                              timeout=_TIMEOUT_INSTALL)
            try:
                os.remove(tmp)
            except OSError:
                pass
            if code in (0, 3010):  # 3010 = 安装成功需重启
                refresh_path()
                return check_node()
            log("MSI 安装失败（退出码 {}），尝试 winget 兜底…".format(code))
        else:
            log("Node.js 镜像下载失败，尝试 winget 兜底…")
    else:
        log("Node.js 镜像索引不可达，尝试 winget 兜底…")
    code, _, _ = _run(["winget", "install", "OpenJS.NodeJS.LTS", "--silent",
                       "--accept-package-agreements"], timeout=_TIMEOUT_INSTALL)
    if code == 0:
        refresh_path()
        return check_node()
    return False, "自动安装失败"


def install_git(on_log=None):
    """Git for Windows：npmmirror 镜像静默装（/VERYSILENT），winget 兜底。
    返回 (ok, text)。"""
    if os.name != "nt":
        return False, "当前版本仅支持 Windows 自动补全"

    def log(m):
        if on_log:
            on_log(m)

    url, name = _git_installer_url()
    if url:
        tmp = os.path.join(tempfile.gettempdir(), "git_installer.exe")
        last = [0]

        def prog(done, total):
            if done - last[0] >= _PROGRESS_EVERY:
                last[0] = done
                log("正在下载 Git 安装包…（{} MB）".format(done // (1 << 20)))

        log("正在下载 Git 安装包（约 75 MB，国内镜像）…")
        if _download(url, tmp, on_progress=prog):
            log("下载完成，静默安装中…")
            code, _, _ = _run([tmp, "/VERYSILENT", "/NORESTART", "/NOCANCEL"],
                              timeout=_TIMEOUT_INSTALL)
            try:
                os.remove(tmp)
            except OSError:
                pass
            if code == 0:
                refresh_path()
                return check_git()
            log("Git 安装失败（退出码 {}），尝试 winget 兜底…".format(code))
        else:
            log("Git 镜像下载失败，尝试 winget 兜底…")
    else:
        log("Git 镜像索引不可达，尝试 winget 兜底…")
    code, _, _ = _run(["winget", "install", "Git.Git", "--silent",
                       "--accept-package-agreements"], timeout=_TIMEOUT_INSTALL)
    if code == 0:
        refresh_path()
        return check_git()
    return False, "自动安装失败"


def install_claude(on_log=None):
    """npm 全局装 @anthropic-ai/claude-code（registry 钉 npmmirror——纪律 #2）。
    返回 (ok, text)。"""
    npm = find_npm()
    if not npm:
        return False, "npm 不可用（Node.js 没装好）"
    _run([npm, "config", "set", "registry", NPM_MIRROR], timeout=60)
    code, _, err = _run([npm, "install", "-g", "@anthropic-ai/claude-code",
                         "--registry=" + NPM_MIRROR], timeout=_TIMEOUT_INSTALL)
    if code != 0:
        return False, (err or "安装失败")[:200]
    refresh_path()
    return check_claude()


def uninstall_claude():
    """npm 全局卸载 CC（demo 同口径）。返回 (ok, text)。"""
    npm = find_npm()
    if not npm:
        return False, "npm 不可用（跳过卸载）"
    code, _, err = _run([npm, "uninstall", "-g", "@anthropic-ai/claude-code"],
                        timeout=300)
    if code != 0:
        return False, (err or "卸载失败")[:200]
    return check_claude()


def _mcp_add_parts():
    """小元AI MCP 注册命令。冻结 exe：--run-mcp 协议入口（安装包零源码可用）；
    源码树：venv python 直跑 mcp_server.py 文件路径（自带 sys.path 修正，
    不依赖 CC 启动时的 cwd）"""
    if getattr(sys, "frozen", False):
        return ["--", sys.executable, "--run-mcp"]
    here = os.path.dirname(os.path.abspath(__file__))
    return ["--", sys.executable, os.path.join(here, "mcp_server.py")]


def register_mcp():
    """claude mcp add xiaoyuan（调用方先 check_mcp 判重）。cwd 定用户主目录
    绕开「是否加到当前项目」交互询问。返回 (ok, text)。"""
    cmd = find_claude()
    if not cmd:
        return False, "Claude Code 未安装"
    code, out, err = _run([cmd, "mcp", "add", "xiaoyuan"] + _mcp_add_parts(),
                          timeout=120, cwd=os.path.expanduser("~"))
    if code != 0:
        return False, (err or out or "注册失败")[:200]
    return check_mcp()


def remove_mcp():
    """claude mcp remove xiaoyuan（还原环境用）。返回 (ok, text)。"""
    cmd = find_claude()
    if not cmd:
        return False, "Claude Code 未安装（跳过）"
    code, _, err = _run([cmd, "mcp", "remove", "xiaoyuan"], timeout=60,
                        cwd=os.path.expanduser("~"))
    if code != 0:
        return False, (err or "移除失败")[:200]
    return True, "已移除"


def launch_claude():
    """新控制台窗口跑原生 Claude Code TUI（.cmd shim 走 cmd 承载）"""
    cmd = find_claude()
    if not cmd:
        raise RuntimeError("未找到 Claude Code，请先「一键补全」")
    if os.name == "nt":
        flags = subprocess.CREATE_NEW_CONSOLE
        if cmd.lower().endswith((".cmd", ".bat")):
            subprocess.Popen([os.environ.get("COMSPEC", "cmd.exe"), "/s", "/c",
                              _join_args([cmd])], creationflags=flags)
            return
        subprocess.Popen([cmd], creationflags=flags)
    else:
        subprocess.Popen([cmd])


# ==================== 编排层 ====================

def deploy(key="", main=None, haiku=None, on_step=None):
    """五层 check-then-act（幂等可重跑）。on_step(step, status, msg)——
    step ∈ node/npm/git/claude/mcp/key；status ∈ info/skip/installed/ok/warn/error。
    key 为空时凭证层只探测现有配置。

    失败口径：Node/npm 缺一不可 → error 中止；Git 失败 warn 继续（CC 本体
    可用，只有恢复/版本功能受影响）；MCP 失败 warn 继续（终端照常可用，
    只是没有小元AI 插件）。返回 (ready, summary)。
    """
    def emit(status, msg, step):
        if on_step:
            on_step(step, status, msg)

    refresh_path()

    ok, txt = check_node()
    if not ok:
        emit("info", "Node.js {}——正在自动补全（国内镜像）".format(txt), "node")
        ok, txt = install_node(on_log=lambda m: emit("info", m, "node"))
        if not ok:
            emit("error", "Node.js {}。请手动安装后重试：{}/latest-v22.x/"
                 .format(txt, NODE_MIRROR), "node")
            return False, "基础环境没装好（Node.js）"
        emit("installed", "Node.js {} 安装完成".format(txt), "node")
    else:
        emit("skip", "Node.js {} 已就绪".format(txt), "node")

    ok, txt = check_npm()
    if not ok:
        emit("error", "npm 不可用（{}）——请重启电脑后重试".format(txt), "npm")
        return False, "基础环境没装好（npm）"
    emit("skip", "npm {} 已就绪".format(txt), "npm")

    ok, txt = check_git()
    if not ok:
        emit("info", "Git {}——正在自动补全（国内镜像）".format(txt), "git")
        ok, txt = install_git(on_log=lambda m: emit("info", m, "git"))
        if not ok:
            emit("warn", "Git {}。Claude Code 仍可用，但恢复/版本功能会缺；"
                 "手动装：{}/".format(txt, GIT_BINARY_API), "git")
        else:
            emit("installed", "Git {} 安装完成".format(txt), "git")
    else:
        emit("skip", "Git {} 已就绪".format(txt), "git")

    ok, txt = check_claude()
    if not ok:
        emit("info", "Claude Code 未安装——正在自动安装（npm 国内镜像，约 1-3 分钟）",
             "claude")
        ok, txt = install_claude(on_log=lambda m: emit("info", m, "claude"))
        if not ok:
            emit("error", "Claude Code 安装失败：{}".format(txt), "claude")
            return False, "Claude Code 没装上（看日志里具体原因）"
        emit("installed", "Claude Code {} 安装完成".format(txt), "claude")
    else:
        emit("skip", "Claude Code {} 已就绪".format(txt), "claude")

    ok, txt = check_mcp()
    if not ok:
        emit("info", "小元AI 插件未注册——正在注册（claude mcp add xiaoyuan）", "mcp")
        ok, txt = register_mcp()
        if not ok:
            emit("warn", "小元AI 插件注册失败（{}）——终端照常可用，只是没有小元AI 插件；"
                 "之后可在终端跑：claude mcp add xiaoyuan -- \"小元AI Agent.exe 安装目录\" --run-mcp"
                 .format(txt), "mcp")
        else:
            emit("installed", "小元AI 插件注册完成", "mcp")
    else:
        emit("skip", "小元AI 插件已注册", "mcp")

    if key:
        n = write_env(key, main=main, haiku=haiku)
        emit("info", "环境变量已写入本机（{} 项）".format(n), "key")
        vok, verr = verify_key(key)
        if vok:
            emit("ok", "Key 验证通过（{}）".format(mask_text(key)), "key")
        else:
            emit("warn", "Key 已写入但验证未通过（{}）——可能是网络或 Key 拼错，"
                 "终端里报错时回来重贴".format(mask_text(verr)), "key")
    elif os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        vok, verr = verify_key(os.environ["ANTHROPIC_AUTH_TOKEN"])
        emit("ok" if vok else "warn", "本机已有 Key（{}）{}".format(
            mask_text(os.environ["ANTHROPIC_AUTH_TOKEN"]),
            "，验证通过" if vok else "，验证未通过：" + mask_text(verr)), "key")
    else:
        emit("skip", "未粘贴 Key——环境已装好；把 Key 粘到输入框点「验证 Key」即可",
             "key")

    return True, "环境就绪——点「打开终端」直接进 Claude Code"


def uninstall_all(on_step=None):
    """还原环境（demo 卸载逻辑 + 补 MCP 移除）：卸载 CC / 移除小元AI MCP /
    清除白名单环境变量 / 恢复 npm registry。Node/Git 不动（demo 同口径）。
    on_step(step, status, msg)，step ∈ claude/mcp/env/registry。"""
    def emit(status, msg, step):
        if on_step:
            on_step(step, status, msg)

    ok, txt = check_claude()
    if ok:
        emit("info", "卸载 Claude Code {}…".format(txt), "claude")
        ok2, txt2 = uninstall_claude()
        emit("ok" if ok2 else "warn", "Claude Code 已卸载" if ok2 else txt2, "claude")
    else:
        emit("skip", "Claude Code 未安装（跳过）", "claude")

    ok, _txt = check_mcp()
    if ok:
        ok2, txt2 = remove_mcp()
        emit("ok" if ok2 else "warn", "小元AI 插件已移除" if ok2 else txt2, "mcp")
    else:
        emit("skip", "小元AI 插件未注册（跳过）", "mcp")

    clear_env()
    emit("ok", "本机 Key 环境变量已清除", "env")

    npm = find_npm()
    if npm:
        _run([npm, "config", "delete", "registry"], timeout=60)
    emit("ok", "npm 源已恢复默认", "registry")

    return True, "已还原（Node.js / Git 未卸载）"
