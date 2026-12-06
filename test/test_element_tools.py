# -*- coding: utf-8 -*-
"""T43-C3（2026-12-06）元素数据查询工具 + 内置数据集 seed：
- 加载器/查找器（load_elements/find_element：符号大小写、英文名、中文名、子串）
- get_element_data 工具（空参索引 / 单元素修剪 / 未命中人话兜底）
- gate 登记 L0（守门：漏登记=云端直连 L3 拦截）
- 内置数据集幂等 seed + 全员可见 + 删除保护
"""
import pytest


def _db_or_skip():
    try:
        from db.session import get_db
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


# ---------------- 加载器 / 查找器（纯离线） ----------------

def test_load_elements_full_table():
    from yuanai_core.pure.elements import load_elements
    els = load_elements()["elements"]
    assert len(els) == 118
    assert [e["number"] for e in els] == list(range(1, 119))


def test_find_element_by_symbol_case_insensitive():
    from yuanai_core.pure.elements import find_element
    assert find_element("Fe")["name_zh"] == "铁"
    assert find_element("fe")["number"] == 26
    assert find_element("FE")["symbol"] == "Fe"


def test_find_element_by_english_name():
    from yuanai_core.pure.elements import find_element
    assert find_element("iron")["symbol"] == "Fe"
    assert find_element("Gold")["number"] == 79


def test_find_element_by_chinese_name_and_substring():
    from yuanai_core.pure.elements import find_element
    assert find_element("锂")["symbol"] == "Li"
    # 中文子串命中（「锕系」只会命中子串，无精确名冲突）
    assert find_element("锕")["symbol"] == "Ac"


def test_find_element_miss_returns_none():
    from yuanai_core.pure.elements import find_element
    assert find_element("不存在的元素") is None
    assert find_element("Xyzw") is None


# ---------------- 工具行为 ----------------

def test_get_element_data_index():
    from yuanai_core.tools.element_tools import get_element_data
    import json
    out = json.loads(get_element_data.invoke({}))
    assert isinstance(out, list) and len(out) == 118
    assert out[0] == {"number": 1, "symbol": "H", "name_zh": "氢", "category_zh": "非金属（双原子）"}
    assert out[25]["name_zh"] == "铁"


def test_get_element_data_single_trimmed():
    from yuanai_core.tools.element_tools import get_element_data
    import json
    out = json.loads(get_element_data.invoke({"symbol_or_name": "锂"}))
    assert out["number"] == 3 and out["name_zh"] == "锂"
    # 修剪后字段集：核心性质在列，无位置/数组等噪音键
    for k in ("atomic_mass", "electronegativity", "summary"):
        assert k in out, k
    for k in ("xpos", "ypos", "shells", "discovered_by"):
        assert k not in out, k


def test_get_element_data_miss_and_fallback():
    from yuanai_core.tools.element_tools import get_element_data
    import json
    out = json.loads(get_element_data.invoke({"symbol_or_name": "Qqq"}))
    assert "error" in out and "未找到元素" in out["error"]


def test_gate_element_tool_l0():
    """守门：get_element_data 必须 L0 直执行（未登记默认 L3 拦截）"""
    from yuanai_core.pure.tool_gate import gate, LEVEL_L0
    v = gate("get_element_data")
    assert v["level"] == LEVEL_L0 and not v["ask"] and not v["block"]


def test_element_tool_registered():
    from yuanai_core.tools import all_tools
    names = {t.name for t in all_tools}
    assert "get_element_data" in names


# ---------------- 内置数据集 seed（需 MySQL） ----------------

def test_builtin_dataset_idempotent_and_visible():
    db = _db_or_skip()
    # 幂等：连调两次返回同一 id，不重复建行
    id1 = db.ensure_builtin_dataset()
    assert id1 > 0, "seed 未建行（检查 api/v1/elements_data.csv 是否存在）"
    id2 = db.ensure_builtin_dataset()
    assert id2 == id1
    # 普通用户可见（source=builtin 全员共享）
    r = db.register_user("__t43_ds_user__", "test1234")
    assert "error" not in r, r
    ds_list = db.get_datasets(r["id"])
    hit = [d for d in ds_list if d["id"] == id1]
    assert hit and hit[0]["source"] == "builtin" and hit[0]["row_count"] == 118
    # 删除保护：内置数据集拒绝删除
    assert db.delete_dataset(id1, r["id"]) is False
    from db.session import User
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(id=r["id"]).first()
        if u:
            sess.delete(u)
        sess.commit()
    finally:
        sess.close()


if __name__ == "__main__":
    print("测试入口：pytest test/test_element_tools.py -v")
