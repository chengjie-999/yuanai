# -*- coding: utf-8 -*-
"""灰度发布测试（T28，2026-11-28）：管理员先行验收后放量。

覆盖：管理员登录带 xy_fe cookie（普通用户无）；release 状态端点鉴权；
promote 目录切换 + 历史落盘 + 幂等拒绝；rollback 备份恢复。
"""
import json
import os
import shutil
import subprocess
import threading

import pytest

from api.v1.admin import release as rel


def _db_or_skip():
    try:
        from db.session import get_db
        return get_db()
    except Exception as e:
        pytest.skip(f"MySQL 不可用: {type(e).__name__}")


@pytest.fixture(scope="module")
def db():
    return _db_or_skip()


@pytest.fixture
def html_root(tmp_path, monkeypatch):
    """模拟服务器前端双目录 + 重定向 HTML 根"""
    root = tmp_path / "html"
    (root / "stable").mkdir(parents=True)
    (root / "next").mkdir()
    (root / "stable" / "version.json").write_text(
        json.dumps({"version": "v1.0.0", "tag": "2026-11-29-share-batch"}), encoding="utf-8")
    (root / "next" / "version.json").write_text(
        json.dumps({"version": "v2.0.0", "tag": "2026-12-11-connection-batch"}), encoding="utf-8")
    (root / "next" / "index.html").write_text("<html>next</html>", encoding="utf-8")
    (root / "stable" / "index.html").write_text("<html>stable</html>", encoding="utf-8")
    monkeypatch.setenv("FRONTEND_HTML_ROOT", str(root))
    import importlib
    importlib.reload(rel)
    return root


@pytest.fixture
def ops_watcher(html_root):
    """模拟前端容器入口脚本的 ops watcher：轮询 .ops/*.sh 并执行，
    写 .out/.done（与 deploy/frontend-entrypoint.sh 同语义）。"""
    if not shutil.which("sh"):
        pytest.skip("需要 sh（Git Bash/WSL）执行 ops 脚本")
    ops_dir = html_root / ".ops"
    stop = threading.Event()

    def watch():
        while not stop.is_set():
            for f in sorted(ops_dir.glob("*.sh")):
                try:
                    with open(str(f) + ".out", "w", encoding="utf-8") as out_f:
                        rc = subprocess.call(["sh", str(f)], stdout=out_f, stderr=subprocess.STDOUT)
                    with open(str(f) + ".done", "w", encoding="utf-8") as df:
                        df.write(str(rc))
                    f.unlink()
                except Exception:
                    pass
            stop.wait(1.0)

    t = threading.Thread(target=watch, daemon=True)
    t.start()
    yield
    stop.set()


def test_admin_login_sets_release_cookie(client, monkeypatch):
    """管理员登录响应含 xy_fe=next cookie；普通用户不含"""
    from api.v1.auth.utils import create_token
    from db.session import get_db
    db = get_db()
    r = db.register_user("__rel_admin__", "test1234", role="admin")
    uid = r.get("id") if not r.get("error") else None
    if uid is None:
        from db.session import User
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__rel_admin__").first().id
    token = create_token(uid, "admin", "__rel_admin__")
    # 直测端点逻辑：登录端点带 cookie——调 login
    resp = client.post("/api/v1/auth/login", json={"username": "__rel_admin__", "password": "test1234"})
    assert resp.status_code == 200
    assert "xy_fe=next" in resp.headers.get("set-cookie", "")
    # 普通用户登录无 cookie
    db.register_user("__rel_user__", "test1234")
    resp2 = client.post("/api/v1/auth/login", json={"username": "__rel_user__", "password": "test1234"})
    assert resp2.status_code == 200
    assert "xy_fe" not in resp2.headers.get("set-cookie", "")


def test_email_login_admin_sets_release_cookie(client, monkeypatch):
    """T63-C1：邮箱验证码登录（管理员）响应含 xy_fe=next cookie；普通用户不含。

    此前 email-login 端点直接返回 dict 且 role 硬编码 user——管理员走邮箱登录
    （R1' 主推通道）永远拿不到灰度 cookie，一直看 stable 老版。
    """
    import api.v1.auth.email_code as ec

    def fake_email_login(email, code, agreed):
        return {"token": "tok", "user_id": 1, "username": "u",
                "display_name": "d", "is_new": False, "avatar": "",
                "has_password": True, "role": fake_email_login.role,
                "agreed": True}

    fake_email_login.role = "admin"
    monkeypatch.setattr(ec, "email_login", fake_email_login)
    resp = client.post("/api/v1/auth/email-login",
                       json={"email": "admin@test.com", "code": "123456"})
    assert resp.status_code == 200
    assert resp.json()["user"]["role"] == "admin"
    assert "xy_fe=next" in resp.headers.get("set-cookie", "")

    fake_email_login.role = "user"
    resp2 = client.post("/api/v1/auth/email-login",
                        json={"email": "user@test.com", "code": "123456"})
    assert resp2.status_code == 200
    assert resp2.json()["user"]["role"] == "user"
    assert "xy_fe" not in resp2.headers.get("set-cookie", "")


def test_admin_api_response_refreshes_cookie(client):
    """T63-C1：admin 任意鉴权 API 响应带 xy_fe 续期 cookie；普通用户不含。

    登录时只设一次、1 天后过期（token 在 localStorage 长期有效）→ 中间件在
    admin 每个响应上刷新 Max-Age，token 有效期内永远看 next。
    """
    from api.v1.auth.utils import create_token
    from db.session import get_db
    db = get_db()
    r = db.register_user("__rel_refresh__", "test1234", role="admin")
    uid = r.get("id") if not r.get("error") else None
    if uid is None:
        from db.session import User
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__rel_refresh__").first().id
    h = {"Authorization": f"Bearer {create_token(uid, 'admin', '__rel_refresh__')}"}
    resp = client.get("/api/v1/auth/prefs", headers=h)
    assert resp.status_code == 200
    assert "xy_fe=next" in resp.headers.get("set-cookie", "")

    db.register_user("__rel_refresh_u__", "test1234")
    r2 = db.get_user_by_username("__rel_refresh_u__")
    h2 = {"Authorization": f"Bearer {create_token(r2.id, 'user', '__rel_refresh_u__')}"}
    resp2 = client.get("/api/v1/auth/prefs", headers=h2)
    assert resp2.status_code == 200
    assert "xy_fe" not in resp2.headers.get("set-cookie", "")


def test_release_status_and_auth(client, html_root, monkeypatch):
    from api.v1.auth.utils import create_token
    from db.session import get_db
    db = get_db()
    r = db.register_user("__rel_status__", "test1234", role="admin")
    uid = r.get("id") if not r.get("error") else None
    if uid is None:
        from db.session import User
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__rel_status__").first().id
    h = {"Authorization": f"Bearer {create_token(uid, 'admin', '__rel_status__')}"}
    # 未鉴权 401
    assert client.get("/api/v1/admin/release").status_code == 401
    st = client.get("/api/v1/admin/release", headers=h).json()
    assert st["stable"] == "v1.0.0" and st["next"] == "v2.0.0"
    assert st["pending_review"] is True
    # T63（2026-12-11）：status 带 tag（验收批次状态判定依据）
    assert st["stable_tag"] == "2026-11-29-share-batch"
    assert st["next_tag"] == "2026-12-11-connection-batch"


def test_release_promote_and_rollback(client, html_root, ops_watcher):
    from api.v1.auth.utils import create_token
    from db.session import get_db
    db = get_db()
    r = db.register_user("__rel_flow__", "test1234", role="admin")
    uid = r.get("id") if not r.get("error") else None
    if uid is None:
        from db.session import User
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__rel_flow__").first().id
    h = {"Authorization": f"Bearer {create_token(uid, 'admin', '__rel_flow__')}"}
    # promote：stable 变 next 版本 + 备份存在
    resp = client.post("/api/v1/admin/release/promote", headers=h)
    assert resp.status_code == 200
    assert resp.json()["stable"] == "v2.0.0"
    # T63：promote 返回并落历史 tag（验收批次状态动态判定的数据源）
    assert resp.json()["tag"] == "2026-12-11-connection-batch"
    assert os.path.isdir(os.path.join(str(html_root), "stable.bak"))
    st = client.get("/api/v1/admin/release", headers=h).json()
    assert st["pending_review"] is False
    # 重复 promote 拒绝（版本一致）
    resp2 = client.post("/api/v1/admin/release/promote", headers=h)
    assert resp2.status_code == 400
    # rollback：恢复旧版
    resp3 = client.post("/api/v1/admin/release/rollback", headers=h)
    assert resp3.status_code == 200
    assert resp3.json()["stable"] == "v1.0.0"
    # 历史记录含两次操作
    st2 = client.get("/api/v1/admin/release", headers=h).json()
    actions = [x["action"] for x in st2["history"]]
    assert "promote" in actions and "rollback" in actions
    # T63：rollback 后历史最新一条带旧 stable 的 tag（回滚恢复的备份）
    assert st2["history"][0]["tag"] == "2026-11-29-share-batch"


def test_acceptance_list_batches_and_status(client, html_root):
    """T63：/admin/acceptance/list 返回 docs/acceptance/ 全部批次 + 状态徽章口径
    （stable_tag 及更早=已验收；之后=待验收，攒批口径=累积批次并集）"""
    from api.v1.auth.utils import create_token
    from db.session import get_db
    db = get_db()
    r = db.register_user("__rel_accl__", "test1234", role="admin")
    uid = r.get("id") if not r.get("error") else None
    if uid is None:
        from db.session import User
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__rel_accl__").first().id
    h = {"Authorization": f"Bearer {create_token(uid, 'admin', '__rel_accl__')}"}
    resp = client.get("/api/v1/admin/acceptance/list", headers=h)
    assert resp.status_code == 200
    data = resp.json()
    assert data["stable_tag"] == "2026-11-29-share-batch"
    tags = {f["tag"]: f["status"] for f in data["files"]}
    # 仓库真实批次文件（测试跑在仓库内，目录列举命中 docs/acceptance/）
    assert tags.get("2026-11-27-voice-batch") == "accepted"
    assert tags.get("2026-11-29-share-batch") == "accepted"
    assert tags.get("2026-12-09-admin-batch") == "pending"
    assert tags.get("2026-12-09-cc-workspace") == "pending"
    assert tags.get("2026-12-11-connection-batch") == "pending"
    # 未鉴权 401（admin 端点）
    assert client.get("/api/v1/admin/acceptance/list").status_code == 401


def test_release_history_recorded_in_models(client, html_root, ops_watcher):
    """历史落 models.json _release（先清理，promote 一次后存在）"""
    from api.v1.models_file import read_models_file
    from api.v1.auth.utils import create_token
    from db.session import get_db
    db = get_db()
    r = db.register_user("__rel_hist__", "test1234", role="admin")
    uid = r.get("id") if not r.get("error") else None
    if uid is None:
        from db.session import User
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__rel_hist__").first().id
    h = {"Authorization": f"Bearer {create_token(uid, 'admin', '__rel_hist__')}"}
    client.post("/api/v1/admin/release/promote", headers=h)
    hist = read_models_file().get("_release") or []
    assert hist and hist[0]["action"] in ("promote", "rollback")
    assert hist[0]["version"]


if __name__ == "__main__":
    print("测试入口：pytest test/test_release.py -v")
