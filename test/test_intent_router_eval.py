"""
意图路由命中率评估脚本测试（T30 P2-10-C2）：scripts/eval_intent_router.py
纯函数——过滤 / 去重 / 指标 / 门禁 / main 退出码（DB 不可用返回 2）。

DB 依赖只出现在 _load_rows，测试全程 monkeypatch 不触网；连 dev MySQL
跑门禁用真实脚本（--days 90 --limit 3000）。
"""

import pytest

import scripts.eval_intent_router as ev


# ---------------- filter_samples（业务过滤） ----------------

def test_filter_samples_basic():
    rows = [
        ("帮我分析这个数据集", None),
        ("带图的消息内容", "[]"),
        ("带图的消息内容", ""),
        ("带图的消息内容", None),
    ]
    out = ev.filter_samples(rows)
    assert len(out) == 4
    assert all(isinstance(m, str) for m in out)


def test_filter_samples_excludes():
    rows = [
        ("你好", None),                                   # <4 字
        ("   ", None),                                    # 纯空白
        (None, None),                                     # 非 str
        ("带图的消息内容", '["http://x/img.png"]'),         # 带图片
        ("带图的消息内容", 'null'),                         # 字符串 null 也在白名单，保留——见下条
        ("data:image/png;base64,AAAA", None),             # base64 内嵌
        ("工具输出\x00META\x00截断边界", None),             # META 产物
        ("__DASHBOARD__ 大屏指令", None),                  # 大屏指令
    ]
    out = ev.filter_samples(rows)
    assert len(out) == 1
    assert out[0] == "带图的消息内容"


def test_filter_samples_keeps_empty_images_forms():
    """images 列空形态（NULL/空串/[]/null/None 字符串）都保留。"""
    for images in (None, "", "[]", "null", "None"):
        assert ev.filter_samples([("带图的消息内容", images)]) == ["带图的消息内容"]


# ---------------- dedup_samples（共享层归一化口径） ----------------

def test_dedup_samples_shared_normalize():
    """去重与分类器同一 _normalize：空格差异视为同一条。"""
    msgs = ["帮我 分析 这个 数据集", "帮我分析这个数据集", "帮我　分析这个数据集", "你好"]
    out = ev.dedup_samples(msgs)
    assert out == ["帮我 分析 这个 数据集", "你好"]


def test_dedup_samples_drops_blank():
    assert ev.dedup_samples(["   ", "", "你好"]) == ["你好"]


# ---------------- compute_metrics（指标口径） ----------------

def test_compute_metrics_buckets():
    """direct / 短消息策略跳过 / 长消息兜底候选三分桶。"""
    msgs = [
        "200+300",                                        # direct
        "你好",                                            # 短
        "字" * 19,                                         # 短（<20 字策略跳过）
        "字" * 20,                                         # 长 general_chat → 候选
        "请帮我分析这个数据集的统计特征并生成图表",           # 长 data_task 1.0 → 非候选
    ]
    m = ev.compute_metrics(msgs)
    assert m["samples"] == 5
    assert m["direct"] == 1
    assert m["short"] == 2
    assert m["long"] == 2
    assert m["model_candidates"] == 1
    assert m["policy_no_model_rate"] == pytest.approx(0.8)
    assert m["distribution"]["direct"] == 1
    assert m["distribution"]["data_task"] == 1
    assert m["distribution"]["general_chat"] == 3
    assert len(m["lowconf"]) == 1
    assert m["lowconf"][0][1] == "general_chat"


def test_compute_metrics_empty():
    m = ev.compute_metrics([])
    assert m["samples"] == 0
    assert m["policy_no_model_rate"] == 0.0
    assert m["distribution"] == {}


# ---------------- gate_passed（90% 门禁） ----------------

def test_gate_passed_threshold():
    def mk(samples, candidates):
        return {"samples": samples,
                "policy_no_model_rate": 1 - candidates / samples if samples else 0.0}

    assert ev.gate_passed(mk(10, 0))          # 100% ≥ 90%
    assert ev.gate_passed(mk(100, 10))        # 90% 恰好过线
    assert not ev.gate_passed(mk(100, 11))    # 89% 未过
    assert not ev.gate_passed(mk(0, 0))       # 零样本无证据 → 不通过


# ---------------- main 退出码（DB 不可用 2 / 未过 1 / 通过 0） ----------------

def test_main_db_unavailable_exits_2(monkeypatch):
    def boom(days, limit):
        raise RuntimeError("mysql connect boom")

    monkeypatch.setattr(ev, "_load_rows", boom)
    assert ev.main(["--no-export"]) == 2


def test_main_zero_samples_exits_2(monkeypatch):
    monkeypatch.setattr(ev, "_load_rows", lambda days, limit: [])
    assert ev.main(["--no-export"]) == 2


def test_main_gate_fail_exits_1(monkeypatch):
    rows = [("字" * 20, None), ("请帮我分析这个数据集的统计特征并生成图表", None)]
    monkeypatch.setattr(ev, "_load_rows", lambda days, limit: rows)
    assert ev.main(["--no-export"]) == 1


def test_main_gate_pass_exits_0(monkeypatch):
    rows = [("请帮我分析这个数据集的统计特征并生成图表", None)] * 10
    monkeypatch.setattr(ev, "_load_rows", lambda days, limit: rows)
    assert ev.main(["--no-export"]) == 0


def test_eval_script_never_imports_db_session():
    """纪律锁死：评估脚本只读取数——禁调 db.session.get_db()
    （其 __init__ 会 create_all + 迁移，DDL 副作用）。
    AST 只扫代码节点，docstring 里的纪律说明天然免疫。"""
    import ast
    src = open(ev.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.module is None or not node.module.startswith("db"), node.module
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("db"), alias.name
        if isinstance(node, ast.Attribute) and node.attr == "get_db":
            raise AssertionError("脚本出现 get_db 属性访问（疑似 db.session.get_db）")
