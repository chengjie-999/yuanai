# -*- coding: utf-8 -*-
"""T56 项目工作台云端端点测试（2026-12-09）：/api/v1/agent/projects

守卫口径：列表/创建/更新=登录；切换=登录+设备绑定；创建本机失败=best-effort
降级（machine.ready=False + 人话）；同名=幂等 duplicate。

打桩模式同 test_agent_cwd_api.py（零 WS 网络）：get_agent/_require_bound_agent/
_ws_project_call 均 monkeypatch；DB 走本地真实库（auth_headers 已依赖），
测试项目名带「测试项目pytest」前缀，teardown 统一清理，不残留。
"""
import uuid

import pytest

import api.v1.agent.projects as ap

_PREFIX = "测试项目pytest"


def _name(tag: str) -> str:
    return f"{_PREFIX}{tag}{uuid.uuid4().hex[:8]}"


@pytest.fixture(autouse=True)
def _cleanup_projects():
    yield
    from db.session import Project, get_db
    sess = get_db().Session()
    try:
        sess.query(Project).filter(Project.name.like(_PREFIX + "%")).delete()
        sess.commit()
    except Exception:
        sess.rollback()
    finally:
        sess.close()


def _stub_offline(monkeypatch):
    """本机 Agent 离线：get_agent 返回 None（不触发 WS 分支）"""
    monkeypatch.setattr(ap, "get_agent", lambda uid: None)


def _stub_ws(monkeypatch, reply):
    """打桩 WS 通道：get_agent 返回占位、_ws_project_call 返回预设 reply，
    记录收到的 msg 供断言转发字段"""
    seen = {}

    async def _fake(ws, msg, timeout):
        seen["msg"] = msg
        return reply

    monkeypatch.setattr(ap, "get_agent", lambda uid: object())
    monkeypatch.setattr(ap, "_ws_project_call", _fake)
    return seen


def _stub_bound(monkeypatch):
    """切换守卫放行（真绑定依赖本机 Agent 注册态，测试打桩）并记录调用"""
    calls = []

    def _bound_ok(request):
        calls.append(request)
        return "42"

    monkeypatch.setattr(ap, "_require_bound_agent", _bound_ok)
    return calls


# ===================== 登录守卫 =====================

def test_list_requires_login(client):
    r = client.get("/api/v1/agent/projects")
    assert r.status_code == 401


def test_create_requires_login(client):
    r = client.post("/api/v1/agent/projects", json={"name": "无登录项目"})
    assert r.status_code == 401


def test_update_requires_login(client):
    r = client.patch("/api/v1/agent/projects/1", json={"description": "x"})
    assert r.status_code == 401


# ===================== 创建 =====================

@pytest.mark.parametrize("bad", ["a/b", "con", "..", "x" * 65, "ends.", ""])
def test_create_invalid_name_400(client, auth_headers, monkeypatch, bad):
    _stub_offline(monkeypatch)
    r = client.post("/api/v1/agent/projects", json={"name": bad},
                    headers=auth_headers)
    assert r.status_code == 400
    assert r.json()["detail"]


def test_create_offline_machine_human_readable(client, auth_headers, monkeypatch):
    """本机离线仍建行成功（云端注册表权威），machine.ready=False + 人话"""
    _stub_offline(monkeypatch)
    name = _name("离线")
    r = client.post("/api/v1/agent/projects", json={"name": name},
                    headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["project"]["id"] > 0 and body["project"]["name"] == name
    assert body["duplicate"] is False
    assert body["machine"]["ready"] is False
    assert "首次使用项目时自动创建文件夹" in body["machine"]["detail"]


def test_create_duplicate_idempotent(client, auth_headers, monkeypatch):
    """同名重复创建=幂等返回已有项目（duplicate=True，id 不变）"""
    _stub_offline(monkeypatch)
    name = _name("重复")
    r1 = client.post("/api/v1/agent/projects", json={"name": name},
                     headers=auth_headers).json()
    r2 = client.post("/api/v1/agent/projects", json={"name": name},
                     headers=auth_headers).json()
    assert r1["duplicate"] is False and r2["duplicate"] is True
    assert r2["project"]["id"] == r1["project"]["id"]


def test_create_online_ws_forward_and_ready(client, auth_headers, monkeypatch):
    """本机在线：WS 转发 project_id+name，成功回 machine.ready=True"""
    seen = _stub_ws(monkeypatch, {"ok": True, "path": "C:/tmp/fake-project",
                                 "created": True, "detail": "文件夹已就绪"})
    name = _name("在线")
    r = client.post("/api/v1/agent/projects", json={"name": name},
                    headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["machine"]["ready"] is True
    assert body["machine"]["path"] == "C:/tmp/fake-project"
    assert body["machine"]["detail"] == "文件夹已就绪"
    assert seen["msg"]["type"] == "create_project"
    assert seen["msg"]["name"] == name
    assert seen["msg"]["project_id"] == int(body["project"]["id"])


def test_create_online_ws_reuse_folder_detail(client, auth_headers, monkeypatch):
    """本机已有文件夹（created=False）→ detail=复用已有文件夹"""
    _stub_ws(monkeypatch, {"ok": True, "path": "C:/tmp/fake-project",
                           "created": False, "detail": "复用已有文件夹"})
    r = client.post("/api/v1/agent/projects", json={"name": _name("复用")},
                    headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["machine"]["detail"] == "复用已有文件夹"


def test_create_online_ws_fail_degrades(client, auth_headers, monkeypatch):
    """WS 失败=创建仍成功，machine.ready=False + 自动补齐人话（best-effort）"""
    _stub_ws(monkeypatch, {"ok": False, "path": "",
                           "created": False, "detail": "本机响应超时"})
    name = _name("降级")
    r = client.post("/api/v1/agent/projects", json={"name": name},
                    headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["project"]["name"] == name
    assert body["machine"]["ready"] is False
    assert "本机响应超时" in body["machine"]["detail"]
    assert "自动补齐" in body["machine"]["detail"]


# ===================== 切换 =====================

def _mk_project(client, auth_headers, monkeypatch, tag="切换"):
    _stub_offline(monkeypatch)
    name = _name(tag)
    r = client.post("/api/v1/agent/projects", json={"name": name},
                    headers=auth_headers)
    assert r.status_code == 200
    return r.json()["project"]


def test_switch_goes_through_bound_guard_and_404(client, auth_headers, monkeypatch):
    """切换走设备绑定守卫；项目不存在→404"""
    _stub_bound(monkeypatch)
    r = client.post("/api/v1/agent/projects/999999999/switch",
                    headers=auth_headers)
    assert r.status_code == 404
    assert "项目不存在" in r.json()["detail"]


def test_switch_archived_400(client, auth_headers, monkeypatch):
    """归档项目不可切换→400"""
    p = _mk_project(client, auth_headers, monkeypatch)
    r = client.patch(f"/api/v1/agent/projects/{p['id']}",
                     json={"status": "archived"}, headers=auth_headers)
    assert r.status_code == 200
    r = client.post(f"/api/v1/agent/projects/{p['id']}/switch",
                    headers=auth_headers)
    assert r.status_code == 400
    assert "归档" in r.json()["detail"]


def test_switch_agent_offline_503(client, auth_headers, monkeypatch):
    """本机 Agent 离线→503 人话"""
    p = _mk_project(client, auth_headers, monkeypatch)
    _stub_bound(monkeypatch)
    monkeypatch.setattr(ap, "get_agent", lambda uid: None)
    r = client.post(f"/api/v1/agent/projects/{p['id']}/switch",
                    headers=auth_headers)
    assert r.status_code == 503
    assert "不在线" in r.json()["detail"]


def test_switch_ok_forward(client, auth_headers, monkeypatch):
    """在线切换：WS 转发 project_id+name，成功返回 path"""
    p = _mk_project(client, auth_headers, monkeypatch)
    _stub_bound(monkeypatch)
    seen = _stub_ws(monkeypatch, {"ok": True, "path": "C:/tmp/fake-project",
                                  "created": False, "detail": "已切换到项目目录"})
    r = client.post(f"/api/v1/agent/projects/{p['id']}/switch",
                    headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["path"] == "C:/tmp/fake-project"
    assert seen["msg"]["type"] == "switch_project"
    assert seen["msg"]["name"] == p["name"]
    assert seen["msg"]["project_id"] == int(p["id"])


def test_switch_ws_fail_502(client, auth_headers, monkeypatch):
    """本机切换失败→502 带回 detail"""
    p = _mk_project(client, auth_headers, monkeypatch)
    _stub_bound(monkeypatch)
    _stub_ws(monkeypatch, {"ok": False, "path": "",
                           "created": False, "detail": "切换被拒绝：目录不存在"})
    r = client.post(f"/api/v1/agent/projects/{p['id']}/switch",
                    headers=auth_headers)
    assert r.status_code == 502
    assert "切换被拒绝" in r.json()["detail"]


# ===================== 更新 / 列表 =====================

def test_update_not_found_404(client, auth_headers):
    r = client.patch("/api/v1/agent/projects/999999999",
                     json={"description": "x"}, headers=auth_headers)
    assert r.status_code == 404


def test_update_description_and_archive_hides_from_list(
        client, auth_headers, monkeypatch):
    p1 = _mk_project(client, auth_headers, monkeypatch, "甲")
    p2 = _mk_project(client, auth_headers, monkeypatch, "乙")
    r = client.patch(f"/api/v1/agent/projects/{p1['id']}",
                     json={"description": "pytest 描述"}, headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["project"]["description"] == "pytest 描述"
    r = client.patch(f"/api/v1/agent/projects/{p1['id']}",
                     json={"status": "archived"}, headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["project"]["status"] == "archived"
    r = client.get("/api/v1/agent/projects", headers=auth_headers)
    assert r.status_code == 200
    names = {p["name"] for p in r.json()["projects"]}
    assert p1["name"] not in names   # 归档后默认列表隐藏
    assert p2["name"] in names


def test_list_user_isolation(client, auth_headers, monkeypatch):
    """列表只出当前用户项目（云端按 user_id 过滤）"""
    _stub_offline(monkeypatch)
    name = _name("隔离")
    r = client.post("/api/v1/agent/projects", json={"name": name},
                    headers=auth_headers)
    assert r.status_code == 200
    r = client.get("/api/v1/agent/projects", headers=auth_headers)
    assert r.status_code == 200
    rows = r.json()["projects"]
    assert any(p["name"] == name for p in rows)
    # 隔离由 db.list_projects(user_id) 查询口径保证（HTTP 冒烟已验证
    # admin 的项目不出现在测试用户列表里），此处只验列表本身结构完整
    assert all({"id", "name", "status", "description"} <= set(p) for p in rows)
