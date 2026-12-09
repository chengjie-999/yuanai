"""T54（2026-12-09）后台内容安全 HTTP 测试：审核标准文档端点（单事实源读仓库
文件）+ 误报关单端点（关单+解冻）。纯函数层（AC 预筛/分级/幂等）见 test_moderation.py。"""
import uuid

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
def admin_headers(db):
    from db.session import User
    from api.v1.auth.utils import create_token
    sess = db.Session()
    try:
        old = sess.query(User).filter_by(username="__mod_admin__").first()
        if old:
            sess.delete(old)
            sess.commit()
    finally:
        sess.close()
    r = db.register_user("__mod_admin__", "test1234", role="admin")
    assert "error" not in r, r
    yield {"Authorization": f"Bearer {create_token(r['id'], 'admin')}"}
    sess = db.Session()
    try:
        u = sess.query(User).filter_by(id=r["id"]).first()
        if u:
            sess.delete(u)
            sess.commit()
    finally:
        sess.close()


def test_standards_requires_admin(client, auth_headers):
    resp = client.get("/api/v1/admin/moderation/standards")
    assert resp.status_code == 401
    resp = client.get("/api/v1/admin/moderation/standards", headers=auth_headers)
    assert resp.status_code == 403


def test_standards_reads_repo_doc(client, admin_headers):
    """单事实源：后台渲染读 docs/moderation-standards.md 仓库文件"""
    resp = client.get("/api/v1/admin/moderation/standards", headers=admin_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "审核标准" in body["content"]


def test_false_positive_missing_404(client, admin_headers):
    resp = client.post("/api/v1/admin/reports/999999999/false-positive",
                       json={"note": "误报"}, headers=admin_headers)
    assert resp.status_code == 404


def test_false_positive_closes_and_unfreezes(client, admin_headers, db):
    """造单 + 冻结 → 误报关单 → 关单 + 解冻（DB 方法本身已有单测，此处验 HTTP 链路）"""
    from datetime import datetime
    from db.session import User
    uid, sid, rid = None, None, None
    try:
        user = db.register_user("__mod_fp_user__", "test1234")
        assert "error" not in user, user
        uid = user["id"]
        sid = f"fp{uuid.uuid4().hex[:20]}"
        rid = db.add_moderation_report(uid, sid, "m-x", "赌博网站", 3, ["赌博网站"], 3)
        assert db.apply_auto_freeze(uid, 3) == 3
        # 冻结验证用短会话（查完即关，防 REPEATABLE READ 快照挡住后续断言）
        s = db.Session()
        try:
            u = s.query(User).filter_by(id=uid).first()
            assert u.frozen_until and u.frozen_until > datetime.utcnow()
        finally:
            s.close()
        resp = client.post(f"/api/v1/admin/reports/{rid}/false-positive",
                           json={"note": "误报"}, headers=admin_headers)
        assert resp.status_code == 200
        assert resp.json().get("unfrozen") is True
        s = db.Session()
        try:
            u = s.query(User).filter_by(id=uid).first()
            assert not (u.frozen_until and u.frozen_until > datetime.utcnow())
        finally:
            s.close()
    finally:
        # 清理：用户 + 工单
        from db.session import AIReport
        s = db.Session()
        try:
            s.query(AIReport).filter(AIReport.session_id == sid).delete()
            s.query(User).filter_by(username="__mod_fp_user__").delete()
            s.commit()
        finally:
            s.close()
