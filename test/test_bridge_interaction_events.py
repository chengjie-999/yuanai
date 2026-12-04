"""T36 C1（2026-12-04）：todo/question 协议事件构造器——形状锁死
（dsh 桥接可复用：适配层归一化后同构发射，形状变动即破坏契约）"""

from yuanai_core.core.schemas import todo_event, question_event


def test_todo_event_basic_shape():
    ev = todo_event([
        {"content": "读代码", "status": "in_progress", "activeForm": "正在读代码"},
        {"content": "跑测试", "status": "pending", "activeForm": "跑测试"},
    ], request_id="r1")
    assert ev.type == "todo"
    assert ev.request_id == "r1"
    assert ev.data["todos"][0] == {"content": "读代码", "status": "in_progress",
                                   "activeForm": "正在读代码"}
    assert len(ev.data["todos"]) == 2


def test_todo_event_sender_inside_data():
    """sender 放 data 内（与 tool_start/progress 同口径），空串不出现键"""
    ev = todo_event([], request_id="r1", sender="claude")
    assert ev.data["sender"] == "claude"
    ev2 = todo_event([], request_id="r1")
    assert "sender" not in ev2.data


def test_todo_event_copies_input_list():
    """事件持有清单快照——调用方后续改原 list 不影响已发事件"""
    src = [{"content": "a", "status": "pending", "activeForm": "a"}]
    ev = todo_event(src)
    src.clear()
    assert len(ev.data["todos"]) == 1


def test_question_event_basic_shape():
    ev = question_event("下一步用哪个数据库？", request_id="r2", sender="claude")
    assert ev.type == "question"
    assert ev.request_id == "r2"
    assert ev.data["question"] == "下一步用哪个数据库？"
    assert ev.data["sender"] == "claude"


def test_question_event_no_sender_key_when_empty():
    ev = question_event("问题", request_id="r2")
    assert "sender" not in ev.data
    assert ev.data["question"] == "问题"


def test_question_event_coerces_to_str():
    ev = question_event(123, request_id="r3")
    assert ev.data["question"] == "123"
