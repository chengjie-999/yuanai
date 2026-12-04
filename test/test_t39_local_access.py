"""
T39（2026-12-04）本地能力对普通用户不开放——信号与端点守卫：
- /auth/check 载荷 has_local_access（无设备行 false / 有设备行 true / admin true）
- /agent/download-exe 无设备用户 403（有设备行放行已在 test_agent_code_download 覆盖）
- 测试自带清理（断言与清理用本文件专属账号，不碰真实数据）
"""
import pytest
import uuid as _uuid


def _db_or_skip():
    try:
        from db.session import get_db
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


def _cleanup_user(db, uid: int):
    from db.session import AgentDevice, User
    sess = db.Session()
    try:
        sess.query(AgentDevice).filter_by(user_id=uid).delete()
        u = sess.query(User).filter_by(id=uid).first()
        if u:
            sess.delete(u)
        sess.commit()
    finally:
        sess.close()


@pytest.fixture(scope="module")
def t39_user(db):
    r = db.register_user("__t39_user__", "test1234")
    assert "error" not in r, r
    yield r
    _cleanup_user(db, r["id"])


def _token(uid: int, role: str = "user"):
    from api.v1.auth.utils import create_token
    return create_token(uid, role)


class TestT39LocalAccess:
    def test_check_has_local_access_plain(self, client, db, t39_user):
        """普通用户（无任何设备行）→ has_local_access=False"""
        r = client.post("/api/v1/auth/check", json={"token": _token(t39_user["id"])})
        assert r.status_code == 200
        d = r.json()
        assert d["valid"] is True
        assert d["user"]["has_local_access"] is False

    def test_check_has_local_access_with_pending_device(self, client, db, t39_user):
        """管理员签发待装码（secret=""）→ has_local_access=True（引导期）"""
        from db.session import AgentDevice
        code = "YUAN-" + str(_uuid.uuid4())[:12].upper()
        sess = db.Session()
        try:
            sess.add(AgentDevice(install_code=code, agent_secret="",
                                 user_id=t39_user["id"]))
            sess.commit()
        finally:
            sess.close()
        r = client.post("/api/v1/auth/check", json={"token": _token(t39_user["id"])})
        assert r.json()["user"]["has_local_access"] is True

    def test_check_has_local_access_admin(self, client, db):
        """admin 无设备行也恒 True"""
        r = db.register_user("__t39_admin__", "test1234", role="admin")
        assert "error" not in r, r
        try:
            resp = client.post("/api/v1/auth/check", json={"token": _token(r["id"], "admin")})
            assert resp.json()["user"]["has_local_access"] is True
        finally:
            _cleanup_user(db, r["id"])

    def test_download_exe_blocked_for_plain_user(self, client, db):
        """无设备行用户带/不带码都 403——端点按用户判，不按码判"""
        r = db.register_user("__t39_dl_user__", "test1234")
        assert "error" not in r, r
        try:
            h = {"Authorization": f"Bearer {_token(r['id'])}"}
            assert client.get("/api/v1/agent/download-exe", headers=h).status_code == 403
        finally:
            _cleanup_user(db, r["id"])

    def test_downloads_empty_for_plain_user(self, client, db):
        """无设备行用户 → 空版本清单（前端下载卡已对其隐藏，端点同口径）"""
        r = db.register_user("__t39_dl2_user__", "test1234")
        assert "error" not in r, r
        try:
            h = {"Authorization": f"Bearer {_token(r['id'])}"}
            resp = client.get("/api/v1/agent/downloads", headers=h)
            assert resp.status_code == 200
            assert resp.json() == {"default_version": "", "versions": []}
        finally:
            _cleanup_user(db, r["id"])
