"""T36 C2（2026-12-04）：桥接交互层纯函数——斜杠命令展开 / TodoWrite 解析 / 提问标记

与 claude_bridge 的 IO 完全解耦（纯逻辑 + 文件路径注入），单测零网络零子进程；
dsh 桥接落地时直接复用（命令展开/提问提取同构，事件发射走 schemas 构造器）。

斜杠命令语义（headless 模式下 CC 不解析 /xxx，由本层展开）：
- /help —— 内置：返回可用命令清单（含用户自定义命令及 description）
- /clear —— 内置：由桥接层处理（清云端会话 → claude 会话映射），本模块只判定
- /其他 —— 查项目 .claude/commands/*.md → 用户级 ~/.claude/commands/*.md
  （同名项目优先——桥接在本项目工作目录内执行）；模板支持 $ARGUMENTS 与 $1..$9
"""

import os
import re

QUESTION_MARKER = "【提问】"

BUILTIN_HELP = "help"
BUILTIN_CLEAR = "clear"

# 命令名白名单（防路径穿越：只允许字母数字下划线连字符）
_COMMAND_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# TodoWrite 归一化字段（多余字段丢弃；content 为空 = 新版 CC 移除条目，不渲染）
_TODO_FIELDS = ("content", "status", "activeForm")

# 工具输出全链路截断上限纪律（CLAUDE.md 第 3 条）：清单/提问都是模型生成物，
# 事件回传+落库+前端渲染三处同受上限约束
_TODO_CAP = 50
_QUESTION_CAP = 5


def _user_commands_dir() -> str:
    return os.path.join(os.path.expanduser("~"), ".claude", "commands")


def _project_commands_dir(project_root: str) -> str:
    return os.path.join(project_root, ".claude", "commands")


def _read_text(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return None


def _frontmatter_description(path: str) -> str:
    """命令文件 frontmatter 的 description 字段（无则空串）"""
    text = _read_text(path) or ""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                s = line.strip()
                if s.startswith("description:"):
                    return s[len("description:"):].strip().strip("\"'")
    return ""


def _load_command_body(path: str) -> str | None:
    """读命令文件：剥 frontmatter（首个 --- 块），返回模板正文"""
    text = _read_text(path)
    if text is None:
        return None
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            text = parts[2]
    return text.strip()


def _substitute_args(template: str, args: list) -> str:
    """$ARGUMENTS = 全部参数空格连接；$1..$9 = 位置参数（缺失空串）"""
    out = template.replace("$ARGUMENTS", " ".join(args))
    for i in range(1, 10):
        out = out.replace(f"${i}", args[i - 1] if i - 1 < len(args) else "")
    return out


def command_entries(project_root: str) -> list:
    """可用自定义命令清单 [{name, scope, description}]——项目优先
    （项目命令遮蔽同名用户级命令）"""
    entries = {}
    for scope, d in (("project", _project_commands_dir(project_root)),
                     ("user", _user_commands_dir())):
        try:
            files = os.listdir(d)
        except Exception:
            continue
        for f in files:
            if not f.endswith(".md"):
                continue
            name = f[:-3]
            if not _COMMAND_NAME_RE.match(name) or name in entries:
                continue
            path = os.path.join(d, f)
            entries[name] = {"name": name, "scope": scope,
                             "description": _frontmatter_description(path),
                             "path": path}
    return list(entries.values())


def help_text(project_root: str) -> str:
    """/help 输出：内置命令 + 自定义命令清单（人话，手机端也能一眼看懂）"""
    lines = [
        "可用斜杠命令：",
        "  /help —— 查看本清单",
        "  /clear —— 开启新会话（清空与本机的上下文）",
    ]
    entries = command_entries(project_root)
    if entries:
        lines.append("自定义命令：")
        for e in entries:
            desc = f" —— {e['description']}" if e["description"] else ""
            lines.append(f"  /{e['name']}{desc}")
    else:
        lines.append("（暂无自定义命令——可在 .claude/commands/ 下放置 *.md 定义）")
    return "\n".join(lines)


def is_clear_command(prompt: str) -> bool:
    """/clear 判定（桥接层清会话映射用；大小写不敏感、忽略首尾空白）"""
    return bool(prompt) and prompt.strip().lower() == f"/{BUILTIN_CLEAR}"


def expand_slash_command(prompt: str, project_root: str) -> tuple:
    """斜杠命令展开。返回 (展开后 prompt, 错误提示)：
    - 非命令 → (None, "")
    - 展开成功（含 /help）→ (文本, "")
    - 未知命令/文件缺失/空模板 → (None, 人话错误)"""
    p = (prompt or "").strip()
    if not p.startswith("/"):
        return None, ""
    body = p[1:].strip()
    if not body:
        return None, "斜杠命令用法：/命令名 [参数]，/help 查看可用命令"
    parts = body.split()
    name = parts[0].lower()
    args = parts[1:]
    if name == BUILTIN_HELP:
        return help_text(project_root), ""
    if name == BUILTIN_CLEAR:
        if args:
            return None, "/clear 不带参数（清空与本机的上下文、开启新会话）"
        return p, ""  # 桥接层识别并处理；此处原样返回不展开
    if not _COMMAND_NAME_RE.match(name):
        return None, f"命令名不合法：/{name}"
    entry = next((e for e in command_entries(project_root) if e["name"] == name), None)
    if entry is None:
        return None, (f"未知命令 /{name}。可用命令：" + help_text(project_root))
    template = _load_command_body(entry["path"])
    if template is None:
        return None, f"命令文件读取失败：/{name}"
    if not template:
        return None, f"命令 /{name} 内容为空"
    return _substitute_args(template, args), ""


def parse_todo_write(tool_name: str, tool_input: dict) -> list | None:
    """TodoWrite tool_use → 归一化清单（None = 非 TodoWrite 或形状不可用）。
    兼容 {todos:[...]}（旧版）与 {oldTodos, newTodos}（新版 CC）两种输入；
    清单每次携带完整新状态 → 前端整组替换渲染。"""
    if not tool_name or tool_input is None or not isinstance(tool_input, dict):
        return None
    if tool_name != "TodoWrite":
        return None
    raw = tool_input.get("todos")
    if raw is None and isinstance(tool_input.get("newTodos"), list):
        raw = tool_input["newTodos"]
    if not isinstance(raw, list):
        return None
    out = []
    for it in raw:
        if not isinstance(it, dict) or not str(it.get("content") or "").strip():
            continue  # 无内容条目（新版 CC 以 null content 表示移除）不渲染
        out.append({k: str(it.get(k) or "") for k in _TODO_FIELDS})
    if len(out) > _TODO_CAP:
        out = out[:_TODO_CAP]
        out.append({"content": f"（另有 {len(raw) - _TODO_CAP} 条任务未显示）",
                    "status": "pending", "activeForm": ""})
    return out or None


def extract_questions(text: str) -> list:
    """从最终文本提取【提问】行（每行一个问题，保持顺序、去重）。
    约定见 question_convention_prompt()——不依赖 SDK/交互终端，桥接通用。"""
    out, seen = [], set()
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith(QUESTION_MARKER):
            q = s[len(QUESTION_MARKER):].strip()
            if q and q not in seen:
                seen.add(q)
                out.append(q)
                if len(out) >= _QUESTION_CAP:
                    break
    return out


def question_convention_prompt() -> str:
    """系统提示追加段（终端 CLI 与云端桥接/委派共用）：需要用户输入时的输出约定"""
    return (
        "\n\n【与用户交互】如果需要用户提供信息、选择或拍板才能继续，"
        f"在回答末尾逐行输出「{QUESTION_MARKER}你的问题」（每行一个问题，"
        "问题要具体、用户一句话能回答）。用户回复后，在下一轮继续原任务。"
        "不需要用户输入时不要输出此标记。"
    )
