"""通话记录落库解析测试（T30 P0-1，2026-11-30；方案 agent-relations-2026-11 §5.2）

只测纯解析（_parse_args/_goal_of）——落库函数依赖 MySQL，由 E2E 冒烟覆盖；
解析失败必须回退而非抛错（落库链路绝不因脏参数炸对话流）。
"""

from api.v1.chat.call_log import _parse_args, _goal_of


def test_parse_args_dict_passthrough():
    assert _parse_args({"prompt": "x"}) == {"prompt": "x"}


def test_parse_args_json_string():
    assert _parse_args('{"prompt": "分析销售数据"}') == {"prompt": "分析销售数据"}


def test_parse_args_bad_string_fallback_empty():
    assert _parse_args("not-json") == {}
    assert _parse_args("") == {}
    assert _parse_args(None) == {}


def test_goal_of_prefers_prompt():
    assert _goal_of({"prompt": "分析销售数据", "message": "x"}) == "分析销售数据"


def test_goal_of_fallbacks():
    assert _goal_of({"instruction": "去下载文件"}) == "去下载文件"
    assert _goal_of({}) == ""
    assert _goal_of({"prompt": "   "}) == ""
