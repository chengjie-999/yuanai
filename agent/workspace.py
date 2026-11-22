# -*- coding: utf-8 -*-
"""工作台文件浏览器（T26，2026-11-23）：本机工作台三区数据提供者。

网页 CC 窗口「工作台」面板经 WS 通道（云端 workspace 端点 → workspace_request
→ 本处理器 → workspace_response）读取本机：
① 智能体记忆文件（data 根的状态文件，敏感字段脱敏）
② 代码监控（CC 工作目录 git 活动：提交趋势/文件类型分布）
③ 成品文件（data/analysis、data/downloads、data/logs 产物浏览）

安全（全部只读）：路径白名单 + realpath 防穿越 + 敏感字段脱敏 +
预览 200KB / 下载 10MB 上限。
"""
import json
import logging
import os
import re

logger = logging.getLogger(__name__)

PREVIEW_MAX = 200 * 1024          # 预览上限（字节）
DOWNLOAD_MAX = 10 * 1024 * 1024   # 下载上限（字节）
MAX_TREE_FILES = 200              # 单目录列出上限

# ① 记忆文件区白名单（data 根下智能体状态文件；不暴露身份文件等敏感面）
MEMORY_FILES = [
    ("agent_config.json", "能力开关：本机启用了哪些智能体"),
    ("vault_sync_state.json", "Obsidian ↔ 知识星球同步状态"),
    ("terminal_sessions.json", "本地终端会话记录"),
    ("claude_sessions.json", "CC 桥接会话映射"),
    ("cc_config.json", "CC 工作目录配置"),
    ("theme.json", "终端主题缓存"),
]

# ③ 成品文件区目录白名单（data 下）
ARTIFACT_DIRS = ("analysis", "downloads", "logs")

_SENSITIVE_KEYS = ("agent_secret", "secret", "token", "password", "apikey",
                   "api_key", "install_code")
_REDACTED = "••••••（已隐藏）"


def _data_root() -> str:
    from utils.data_path import root_path
    return os.path.join(root_path(), "data")


def _redact(obj):
    """递归脱敏：键名命中敏感清单 → 值替换（dict 深拷贝）"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if any(s in str(k).lower() for s in _SENSITIVE_KEYS):
                out[k] = _REDACTED
            else:
                out[k] = _redact(v)
        return out
    if isinstance(obj, list):
        return [_redact(x) for x in obj]
    return obj


def _safe_read_json(path: str) -> dict:
    """读 JSON 文件（脱敏）；失败返回 {"__error__": ...}"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return _redact(data)
    except Exception as e:
        return {"__error__": f"读取失败：{type(e).__name__}"}


def _safe_join(base: str, rel: str) -> str:
    """白名单内相对路径解析：realpath 必须落在 base 内；越界返回空串"""
    rel = (rel or "").replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        return ""
    base_real = os.path.realpath(base)
    target = os.path.realpath(os.path.join(base_real, rel))
    if target != base_real and not target.startswith(base_real + os.sep):
        return ""
    return target


# ---------------- 工作目录 ----------------

def workspace_info() -> dict:
    """当前 CC 工作目录 + 来源（面板顶部工作目录条）"""
    from agent.cc_workspace import resolve_project_dir
    proj = resolve_project_dir()
    custom = os.path.isfile(os.path.join(_data_root(), "cc_config.json"))
    return {"project_dir": proj,
            "source": "自定义" if custom else "默认",
            "exists": os.path.isdir(proj)}


# ---------------- ① 记忆文件区 ----------------

def _memory_tree() -> list:
    root = _data_root()
    out = []
    for name, note in MEMORY_FILES:
        path = os.path.join(root, name)
        size = os.path.getsize(path) if os.path.isfile(path) else 0
        out.append({"name": name, "note": note, "size": size,
                    "exists": os.path.isfile(path)})
    return out


def _read_memory_file(name: str) -> dict:
    if name not in {m[0] for m in MEMORY_FILES}:
        return {"ok": False, "detail": "不在记忆文件白名单"}
    path = os.path.join(_data_root(), name)
    if not os.path.isfile(path):
        return {"ok": False, "detail": "文件不存在"}
    if os.path.getsize(path) > PREVIEW_MAX:
        return {"ok": True, "too_large": True,
                "detail": f"文件超过预览上限（{os.path.getsize(path) // 1024}KB），请在电脑上打开"}
    return {"ok": True, "content": _safe_read_json(path)}


# ---------------- ② 代码监控区 ----------------

def _git_activity() -> dict:
    """CC 工作目录 git 活动：最近 30 次提交 + 文件类型分布。无 git 人话引导"""
    import subprocess
    from agent.cc_workspace import resolve_project_dir
    proj = resolve_project_dir()
    if not os.path.isdir(os.path.join(proj, ".git")):
        return {"has_git": False, "project_dir": proj,
                "detail": "当前工作目录不是 git 仓库。可切换工作目录到你的代码仓库，"
                          "这里会显示提交趋势与文件类型分布。"}
    try:
        out = subprocess.run(
            ["git", "log", "-30", "--date=short",
             "--pretty=format:%h|%ad|%an|%s"],
            cwd=proj, capture_output=True, text=True, timeout=15,
            encoding="utf-8", errors="replace")
        commits = []
        for line in (out.stdout or "").strip().splitlines():
            parts = line.split("|", 3)
            if len(parts) == 4:
                commits.append({"hash": parts[0], "date": parts[1],
                                "author": parts[2], "subject": parts[3][:120]})
        files = subprocess.run(
            ["git", "ls-files"], cwd=proj, capture_output=True, text=True,
            timeout=15, encoding="utf-8", errors="replace")
        ext_map = {}
        for f in (files.stdout or "").strip().splitlines():
            ext = os.path.splitext(f)[1].lower() or "(无扩展名)"
            ext_map[ext] = ext_map.get(ext, 0) + 1
        dist = sorted(ext_map.items(), key=lambda x: -x[1])[:12]
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=proj,
                                capture_output=True, text=True, timeout=10,
                                encoding="utf-8", errors="replace")
        return {"has_git": True, "project_dir": proj,
                "branch": (branch.stdout or "").strip() or "unknown",
                "commits": commits,
                "file_dist": [{"ext": e, "count": c} for e, c in dist],
                "total_files": sum(c for _, c in dist)}
    except Exception as e:
        return {"has_git": False, "project_dir": proj,
                "detail": f"git 读取失败：{type(e).__name__}（确认电脑上安装了 git）"}


# ---------------- ③ 成品文件区 ----------------

def _artifact_tree(rel: str = "") -> list:
    """成品目录树（一层）；rel 白名单内子目录"""
    root = _data_root()
    base = os.path.join(root, rel) if rel else root
    if rel and rel.split("/")[0] not in ARTIFACT_DIRS:
        return []
    if not os.path.isdir(base):
        return []
    out = []
    try:
        for name in sorted(os.listdir(base))[:MAX_TREE_FILES]:
            full = os.path.join(base, name)
            if os.path.isdir(full):
                out.append({"name": name, "is_dir": True})
            else:
                out.append({"name": name, "is_dir": False,
                            "size": os.path.getsize(full)})
    except OSError:
        pass
    return out


def _read_artifact(rel: str) -> dict:
    """预览成品文件（目录白名单 + 文本类型 + 大小上限）"""
    if rel.split("/")[0] not in ARTIFACT_DIRS:
        return {"ok": False, "detail": "不在成品文件区白名单"}
    root = _data_root()
    path = _safe_join(root, rel)
    if not path or not os.path.isfile(path):
        return {"ok": False, "detail": "文件不存在"}
    size = os.path.getsize(path)
    if size > PREVIEW_MAX:
        return {"ok": True, "too_large": True,
                "detail": f"文件 {size // 1024}KB 超过预览上限，请在电脑上打开：{path}"}
    ext = os.path.splitext(rel)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".exe", ".zip", ".xlsx", ".pdf"):
        return {"ok": True, "too_large": False, "binary": True,
                "detail": f"二进制文件（{ext}），请在电脑上打开：{path}"}
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        return {"ok": True, "content": text, "path": path}
    except Exception as e:
        return {"ok": False, "detail": f"读取失败：{type(e).__name__}"}


# ---------------- WS 入口 ----------------

def handle_workspace_request(op: str, payload: dict) -> dict:
    """workspace_request 消息入口 → dict（ws_client 直接序列化回 workspace_response）"""
    payload = payload or {}
    try:
        if op == "info":
            return {"ok": True, **workspace_info()}
        if op == "tree":
            return {"ok": True,
                    "memory": _memory_tree(),
                    "artifacts": _artifact_tree(),
                    "git": _git_activity()}
        if op == "file":
            kind = payload.get("kind", "")
            path = payload.get("path", "")
            if kind == "memory":
                return _read_memory_file(path)
            if kind == "artifact":
                return _read_artifact(path)
            return {"ok": False, "detail": "kind 仅支持 memory/artifact"}
        if op == "git":
            return {"ok": True, **_git_activity()}
        if op == "dir_tree":
            # 成品区子目录展开（一层）
            return {"ok": True, "items": _artifact_tree(payload.get("path", ""))}
        if op == "set_dir":
            path = str(payload.get("path", "")).strip()
            return _set_project_dir(path)
        if op == "pick_dir":
            return _pick_project_dir()
        return {"ok": False, "detail": f"不支持的操作 {op}"}
    except Exception as e:
        logger.warning("workspace 处理异常: %s", e)
        return {"ok": False, "detail": f"处理失败：{type(e).__name__}"}


def _set_project_dir(path: str) -> dict:
    """切换 CC 工作目录（web↔本地同步：写 cc_config.json，resolve 动态解析热生效）"""
    from agent import cc_workspace
    if not path:
        return {"ok": False, "detail": "请输入目录路径"}
    if not os.path.isdir(path):
        return {"ok": False, "detail": f"目录不存在：{path}"}
    if path in (os.path.abspath(os.sep),) or os.path.abspath(path) == os.path.expanduser("~"):
        return {"ok": False, "detail": "不能使用盘符根目录或用户主目录作为工作目录"}
    try:
        cc_workspace.set_project_dir(path)
    except ValueError as e:
        return {"ok": False, "detail": str(e)}
    return {"ok": True, "project_dir": os.path.abspath(path),
            "detail": "工作目录已切换（下一轮任务立即生效）"}


def _pick_project_dir() -> dict:
    """本机弹出原生目录选择器（复用 cc_workspace.pick_directory 通道）；
    由 Agent 主线程事件循环外执行（该函数在 WS 回调线程中，pick_directory
    内部用独立进程 + UTF-8 临时文件回传，线程安全）"""
    from agent import cc_workspace
    chosen = cc_workspace.pick_directory()
    if not chosen:
        return {"ok": False, "detail": "未选择目录（或已取消）"}
    return _set_project_dir(chosen)
