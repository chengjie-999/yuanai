"""
T43（2026-12-06）元素周期表数据端点：
- GET /api/v1/elements 未登录 401（站点惯例登录后访问）
- 登录后 200：118 条、按原子序数排序、字段完整（含中文名/类别映射 + 热力字段键）
"""
import pytest


def _db_or_skip():
    try:
        from db.session import get_db
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


@pytest.fixture(scope="module")
def el_user(db):
    r = db.register_user("__t43_el_user__", "test1234")
    assert "error" not in r, r
    yield r
    from db.session import User
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(id=r["id"]).first()
        if u:
            sess.delete(u)
        sess.commit()
    finally:
        sess.close()


def _token(uid: int, role: str = "user"):
    from api.v1.auth.utils import create_token
    return create_token(uid, role)


class TestElementsApi:
    def test_unauthorized(self, client):
        assert client.get("/api/v1/elements").status_code == 401

    def test_list_elements(self, client, el_user):
        h = {"Authorization": f"Bearer {_token(el_user['id'])}"}
        resp = client.get("/api/v1/elements", headers=h)
        assert resp.status_code == 200
        els = resp.json()["elements"]
        assert len(els) == 118
        assert [e["number"] for e in els] == list(range(1, 119))

    def test_element_fields(self, client, el_user):
        h = {"Authorization": f"Bearer {_token(el_user['id'])}"}
        els = client.get("/api/v1/elements", headers=h).json()["elements"]
        by_num = {e["number"]: e for e in els}
        fe = by_num[26]
        # 中英文名 + 类别映射
        assert fe["name"] == "Iron" and fe["name_zh"] == "铁"
        assert fe["category_zh"] == "过渡金属" and fe["phase_zh"] == "固态"
        # 热力字段键齐全（值可为 null——超重元素无测量数据）
        for f in ("electronegativity", "ionization_energy", "electron_affinity",
                  "atomic_radius", "density", "melt", "boil"):
            assert f in fe, f
        # 核心性质抽查（IUPAC 参考值）
        assert fe["electronegativity"] == 1.83
        assert fe["melt"] == 1811
        assert by_num[1]["name_zh"] == "氢"
        assert by_num[79]["name_zh"] == "金"
