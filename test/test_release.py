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
    (root / "stable" / "version.json").write_text(json.dumps({"version": "v1.0.0"}), encoding="utf-8")
    (root / "next" / "version.json").write_text(json.dumps({"version": "v2.0.0"}), encoding="utf-8")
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
