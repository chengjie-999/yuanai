"""网站双面接口测试（T22，2026-11-20 用户立项：给人看 + 给智能体看）

端点 /api/v1/agents/{name}.md：公开白名单文档（无鉴权）+ todo 看板凭据校验
（admin JWT 或设备凭据绑定 admin 二选一）。路径穿越靠白名单查表天然防（不
解析用户路径）；middleware PUBLIC_PATHS 放行、端点自鉴权。
"""

import pytest

from db.session import get_db, AgentDevice, User


@pytest.fixture()
def admin_user(client):
    """自建 admin 测试账号（绝不撞本地真实 admin）；已存在则复用（幂等）"""
    db = get_db()
    r = db.register_user("__test_docs_admin__", "test1234", role="admin")
    if r.get("id"):
        return r["id"]
    with db.session() as sess:
        return sess.query(User).filter_by(username="__test_docs_admin__").first().id


@pytest.fixture()
def admin_headers(client, admin_user):
    resp = client.post("/api/v1/auth/login", json={
        "username": "__test_docs_admin__",
        "password": "test1234",
    })
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture()
def user_headers(client):
    db = get_db()
    db.register_user("__test_docs_user__", "test1234")
    resp = client.post("/api/v1/auth/login", json={
        "username": "__test_docs_user__",
        "password": "test1234",
    })
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture()
def device(admin_user):
    """绑定 admin 的设备（device 通道用）；清残留 + 用后清理防 install_code 撞唯一索引"""
    db = get_db()
    with db.session() as sess:
        sess.query(AgentDevice).filter_by(install_code="DOCS-CODE").delete()
        dev = AgentDevice(install_code="DOCS-CODE", agent_secret="DOCS-SECRET",
                          user_id=admin_user, machine_name="测试设备")
        sess.add(dev)
        sess.commit()
        dev_id = dev.id
    yield dev_id
    with db.session() as sess:
        sess.query(AgentDevice).filter_by(id=dev_id).delete()
        sess.commit()


def _dev_headers(device_id: int) -> dict:
    return {"X-Agent-Id": str(device_id), "X-Agent-Secret": "DOCS-SECRET"}


def test_public_doc_no_auth(client):
    """公开文档无鉴权可读 + content-type + 内容来自仓库文件"""
    r = client.get("/api/v1/agents/readme.md")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert "小元AI" in r.text or "多智能体" in r.text

    r = client.get("/api/v1/agents/claude.md")
    assert r.status_code == 200
    # T24 瘦身后断言词更新（746→90 行；「不可妥协纪律」是骨架稳定标题）
    assert "不可妥协纪律" in r.text or "项目概览" in r.text


def test_etag_conditional_304(client):
    """T67-A4：ETag 条件请求——响应带内容 sha1 强 ETag + no-cache（必再验证）；
    匹配 If-None-Match → 304 无 body；不匹配 → 200；凭据文档 304 仍在鉴权之后"""
    r = client.get("/api/v1/agents/readme.md")
    assert r.status_code == 200
    etag = r.headers.get("ETag")
    assert etag and etag.startswith('"') and len(etag) == 42  # sha1 hex 40 + 双引号
    assert r.headers["Cache-Control"] == "no-cache"

    r2 = client.get("/api/v1/agents/readme.md", headers={"If-None-Match": etag})
    assert r2.status_code == 304
    assert r2.text == ""  # 304 无 body，省带宽

    r3 = client.get("/api/v1/agents/readme.md", headers={"If-None-Match": '"deadbeef"'})
    assert r3.status_code == 200

    # 凭据文档：无凭据即使带匹配 ETag 也是 403（鉴权先于 304，不泄露存在性）
    r4 = client.get("/api/v1/agents/todo.md", headers={"If-None-Match": etag})
    assert r4.status_code == 403


def test_unknown_name_404(client):
    """白名单外一律 404（不泄露文档是否存在）"""
    assert client.get("/api/v1/agents/secret.md").status_code == 404


def test_path_traversal_rejected(client):
    """路径穿越：白名单查表天然拒——../../ 之类不解析直接 404"""
    for name in ("..%2F..%2F.env", "....//....//.env"):
        r = client.get(f"/api/v1/agents/{name}.md")
        assert r.status_code in (400, 404, 422)


def test_todo_requires_credential(client):
    """todo 无凭据 403；普通用户 JWT 也 403"""
    r = client.get("/api/v1/agents/todo.md")
    assert r.status_code == 403

    db = get_db()
    db.register_user("__test_docs_user__", "test1234")
    resp = client.post("/api/v1/auth/login", json={
        "username": "__test_docs_user__", "password": "test1234"})
    h = {"Authorization": f"Bearer {resp.json()['token']}"}
    assert client.get("/api/v1/agents/todo.md", headers=h).status_code == 403


def test_todo_admin_jwt(client, admin_headers):
    """admin JWT 可读 todo（看板内容在响应里）"""
    r = client.get("/api/v1/agents/todo.md", headers=admin_headers)
    assert r.status_code == 200
    assert "开发待办看板" in r.text


def test_todo_device_bound_admin(client, device):
    """设备凭据 + 绑定 admin → 200"""
    r = client.get("/api/v1/agents/todo.md", headers=_dev_headers(device))
    assert r.status_code == 200
    assert "开发待办看板" in r.text


def test_todo_device_bound_non_admin_403(client):
    """设备凭据绑定普通用户 → 403（权限控制核心）"""
    db = get_db()
    r = db.register_user("__test_docs_devuser__", "test1234")
    uid = r["id"] if r.get("id") else None
    if not uid:
        with db.session() as sess:
            uid = sess.query(User).filter_by(username="__test_docs_devuser__").first().id
    with db.session() as sess:
        sess.query(AgentDevice).filter_by(install_code="DOCS-CODE2").delete()
        dev = AgentDevice(install_code="DOCS-CODE2", agent_secret="DOCS-SECRET2",
                          user_id=uid, machine_name="普通设备")
        sess.add(dev)
        sess.commit()
        dev_id = dev.id
    try:
        r = client.get("/api/v1/agents/todo.md",
                       headers={"X-Agent-Id": str(dev_id), "X-Agent-Secret": "DOCS-SECRET2"})
        assert r.status_code == 403
    finally:
        with db.session() as sess:
            sess.query(AgentDevice).filter_by(id=dev_id).delete()
            sess.commit()


def test_acceptance_batch_docs(client):
    """T63（2026-12-11）：验收文档分版本——acceptance 入口=流程规范 README；
    acceptance-<tag> 批次清单公开可读（目录查表）；不存在的 tag / 穿越一律 404"""
    r = client.get("/api/v1/agents/acceptance.md")
    assert r.status_code == 200
    assert "部署三要点" in r.text

    r2 = client.get("/api/v1/agents/acceptance-2026-12-11-connection-batch.md")
    assert r2.status_code == 200
    assert "M1" in r2.text  # 批次清单内容来自仓库文件

    # 不存在的 tag 404（不泄露目录）
    assert client.get("/api/v1/agents/acceptance-9999-99-99-nope.md").status_code == 404
    # 路径穿越：tag 命中目录查表（真实文件名）才放行，%2F 编码的 ../ 不解析
    assert client.get("/api/v1/agents/acceptance-..%2F..%2F.env.md").status_code in (400, 404, 422)


def test_todo_bad_device_secret_403(client, device):
    """设备凭据错误 → 403（不是 401 泄露分支）"""
    r = client.get("/api/v1/agents/todo.md",
                   headers={"X-Agent-Id": str(device), "X-Agent-Secret": "WRONG"})
    assert r.status_code == 403
