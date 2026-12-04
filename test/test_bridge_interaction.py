"""T36 C2（2026-12-04）：桥接交互层纯函数测试——斜杠命令展开 / TodoWrite 解析 /
提问标记（dsh 桥接复用的同一套逻辑）"""

import pytest

from agent.bridge_interaction import (
    QUESTION_MARKER, expand_slash_command, extract_questions, help_text,
    is_clear_command, parse_todo_write, question_convention_prompt,
)


@pytest.fixture
def project_root(tmp_path):
    """项目命令目录 + 两个自定义命令"""
    cmds = tmp_path / ".claude" / "commands"
    cmds.mkdir(parents=True)
    (cmds / "review.md").write_text(
        "---\ndescription: 审查最近改动\n---\n"
        "请审查最近改动$ARGUMENTS，重点看 $1 和 $2。\n", encoding="utf-8")
    (cmds / "plain.md").write_text("直接执行：$ARGUMENTS\n", encoding="utf-8")
    (cmds / "empty.md").write_text("---\ndescription: 空模板\n---\n", encoding="utf-8")
    (cmds / "evil..name.md").write_text("不应被枚举\n", encoding="utf-8")
    return str(tmp_path)


# ---------- 斜杠命令展开 ----------

def test_expand_non_slash_returns_none(project_root):
    expanded, err = expand_slash_command("帮我看看代码", project_root)
    assert expanded is None and err == ""


def test_expand_project_command_with_args(project_root):
    expanded, err = expand_slash_command("/review 全部文件 登录 注册", project_root)
    assert err == ""
    # frontmatter 被剥掉；$ARGUMENTS=全部参数、$1/$2=位置参数（CC 语义）
    assert expanded == "请审查最近改动全部文件 登录 注册，重点看 全部文件 和 登录。"


def test_expand_command_without_args(project_root):
    expanded, err = expand_slash_command("/plain", project_root)
    assert expanded == "直接执行："
    assert err == ""


def test_expand_help_lists_commands(project_root):
    expanded, err = expand_slash_command("/help", project_root)
    assert err == ""
    assert "/help" in expanded and "/clear" in expanded
    assert "/review —— 审查最近改动" in expanded
    assert "evil..name" not in expanded  # 非法名不枚举


def test_expand_unknown_command_gives_human_hint(project_root):
    expanded, err = expand_slash_command("/nope", project_root)
    assert expanded is None
    assert "未知命令 /nope" in err and "/help" in err


def test_expand_rejects_path_traversal_name(project_root):
    expanded, err = expand_slash_command("/../secrets", project_root)
    assert expanded is None and "不合法" in err


def test_expand_empty_template_is_error(project_root):
    expanded, err = expand_slash_command("/empty", project_root)
    assert expanded is None and "内容为空" in err


def test_expand_bare_slash_hint(project_root):
    expanded, err = expand_slash_command("/", project_root)
    assert expanded is None and "用法" in err


def test_clear_passthrough_and_is_clear_command(project_root):
    expanded, err = expand_slash_command("/clear", project_root)
    assert expanded == "/clear" and err == ""
    assert is_clear_command("/clear")
    assert is_clear_command("  /CLEAR  ")
    assert not is_clear_command("/clear all")
    assert not is_clear_command("")
    # /clear 带参数 → 用法提示而非透传给 CC
    expanded, err = expand_slash_command("/clear all", project_root)
    assert expanded is None and "不带参数" in err


def test_user_level_fallback_and_project_precedence(project_root, tmp_path, monkeypatch):
    # 用户级命令兜底：项目没有时落到 ~/.claude/commands
    user_cmds = tmp_path / "home" / ".claude" / "commands"
    user_cmds.mkdir(parents=True)
    (user_cmds / "mypet.md").write_text("用户级命令 $ARGUMENTS", encoding="utf-8")
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    import agent.bridge_interaction as bi
    monkeypatch.setattr(bi, "_user_commands_dir", lambda: str(user_cmds))
    expanded, err = expand_slash_command("/mypet hi", project_root)
    assert err == "" and expanded == "用户级命令 hi"
    # 同名遮蔽：项目 review 存在时用户级同名不生效
    (user_cmds / "review.md").write_text("用户级 review", encoding="utf-8")
    expanded, _ = expand_slash_command("/review", project_root)
    assert "重点看" in expanded  # 仍是项目版


# ---------- TodoWrite 解析 ----------

def test_parse_todo_write_old_shape():
    out = parse_todo_write("TodoWrite", {"todos": [
        {"content": "读代码", "status": "in_progress", "activeForm": "正在读代码"},
        {"content": "跑测试", "status": "pending", "activeForm": "跑测试"},
    ]})
    assert out == [
        {"content": "读代码", "status": "in_progress", "activeForm": "正在读代码"},
        {"content": "跑测试", "status": "pending", "activeForm": "跑测试"},
    ]


def test_parse_todo_write_new_shape_new_todos():
    out = parse_todo_write("TodoWrite", {"oldTodos": [], "newTodos": [
        {"content": "新任务", "status": "pending", "activeForm": "新任务"},
    ]})
    assert out == [{"content": "新任务", "status": "pending", "activeForm": "新任务"}]


def test_parse_todo_write_drops_empty_content():
    out = parse_todo_write("TodoWrite", {"newTodos": [
        {"content": None, "status": "completed", "activeForm": ""},
        {"content": "  ", "status": "pending", "activeForm": ""},
        {"content": "有效", "status": "in_progress", "activeForm": "有效"},
    ]})
    assert out == [{"content": "有效", "status": "in_progress", "activeForm": "有效"}]


def test_parse_todo_write_non_todo_tool_is_none():
    assert parse_todo_write("Bash", {"command": "ls"}) is None
    assert parse_todo_write("TodoWrite", None) is None
    assert parse_todo_write("TodoWrite", {"todos": "junk"}) is None
    assert parse_todo_write("TodoWrite", {"todos": []}) is None


def test_parse_todo_write_coerces_fields_to_str():
    out = parse_todo_write("TodoWrite", {"todos": [{"content": 42, "status": 1, "activeForm": None}]})
    assert out == [{"content": "42", "status": "1", "activeForm": ""}]


def test_parse_todo_write_caps_at_50():
    out = parse_todo_write("TodoWrite", {"todos": [
        {"content": f"任务{i}", "status": "pending", "activeForm": ""} for i in range(60)
    ]})
    assert len(out) == 51
    assert out[49]["content"] == "任务49"
    assert "另有 10 条" in out[50]["content"]


# ---------- 提问标记 ----------

def test_extract_questions_single():
    text = f"我先查一下。\n{QUESTION_MARKER}用 MySQL 还是 SQLite？"
    assert extract_questions(text) == ["用 MySQL 还是 SQLite？"]


def test_extract_questions_multiple_dedup():
    text = (f"{QUESTION_MARKER}问题一？\n中间说明\n"
            f"{QUESTION_MARKER}问题二\n{QUESTION_MARKER}问题一？")
    assert extract_questions(text) == ["问题一？", "问题二"]


def test_extract_questions_none_without_marker():
    assert extract_questions("普通回答，没有提问。") == []
    assert extract_questions("") == []
    assert extract_questions(None) == []


def test_extract_questions_skips_empty_marker_line():
    assert extract_questions(f"{QUESTION_MARKER}  \n{QUESTION_MARKER}有效的") == ["有效的"]


def test_extract_questions_caps_at_5():
    text = "\n".join(f"{QUESTION_MARKER}问题{i}" for i in range(9))
    out = extract_questions(text)
    assert out == [f"问题{i}" for i in range(5)]


def test_question_convention_contains_marker():
    assert QUESTION_MARKER in question_convention_prompt()


# ---------- 帮助清单 ----------

def test_help_text_builtins_always_present(tmp_path):
    text = help_text(str(tmp_path))
    assert "/help" in text and "/clear" in text
    assert "暂无自定义命令" in text
