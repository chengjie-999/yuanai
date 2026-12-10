# -*- coding: utf-8 -*-
"""T23-P0 安全止血测试（2026-11-22）——四维扫描 P0 修复的回归与攻击场景复测。

覆盖：① 全局模型分配/音色越权（普通用户 403、admin 白名单校验）
② /agent/usage 用量伪造（user_id 强制绑定推导、未绑定 403）
③ 知识库图片越权（私有源仅本人；SVG 响应头 attachment+CSP）
④ 限流身份（XFF 采信规则：内网直连方 + TRUST_PROXY_HEADERS 开关）
⑤ LLM 代理配额 + 输入侧内容安全闸
（③' 前端 SVG sanitize 为零依赖浏览器函数，由 tsc/build + 手写场景覆盖）
"""
import os
import sys
import json
import secrets
import uuid as _uuid

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from utils.data_path import root_path

_MODELS_PATH = os.path.join(root_path(), "data", "models.json")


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
def models_file_backup():
    """备份/恢复 data/models.json（端点写真实文件，与本地开发共享）"""
    backup = None
    if os.path.exists(_MODELS_PATH):
        with open(_MODELS_PATH, "r", encoding="utf-8") as f:
            backup = f.read()
    yield
    if backup is None:
        if os.path.exists(_MODELS_PATH):
            os.remove(_MODELS_PATH)
    else:
        with open(_MODELS_PATH, "w", encoding="utf-8") as f:
            f.write(backup)


@pytest.fixture
def settings_restore():
    """恢复 settings 全局状态（端点 reload 会原地改 AGENT_MODEL_MAP/VOICE_MAP）"""
    import config.settings as s
    amap = dict(s.AGENT_MODEL_MAP)
    vmap = dict(s.AGENT_VOICE_MAP)
    yield
    s.AGENT_MODEL_MAP.clear(); s.AGENT_MODEL_MAP.update(amap)
    s.AGENT_VOICE_MAP.clear(); s.AGENT_VOICE_MAP.update(vmap)


def _register_user(db, username, role="user"):
    from db.session import User
    r = db.register_user(username, "test1234", role=role)
    if "error" in r:
        with db.session() as sess:
            return sess.query(User).filter_by(username=username).first().id
    return r["id"]


@pytest.fixture
def admin_headers(db):
    """自建 admin 测试账号 → JWT headers（require_admin 端点用）"""
    from api.v1.auth.utils import create_token
    uid = _register_user(db, "__p0_admin__", role="admin")
    token = create_token(uid, "admin", "__p0_admin__")
    return {"Authorization": f"Bearer {token}"}


# ==================== ① 全局模型分配/音色越权 ====================

def test_user_cannot_update_agent_models(client, auth_headers, models_file_backup, settings_restore):
    """普通用户 PUT /auth/agent-models → 403（此前可改全站模型分配）"""
    r = client.put("/api/v1/auth/agent-models", headers=auth_headers,
                   json={"role": "orchestrator", "model_id": "deepseek-flash"})
    assert r.status_code == 403


def test_user_cannot_update_agent_voices(client, auth_headers, models_file_backup, settings_restore):
    r = client.put("/api/v1/auth/agent-voices", headers=auth_headers,
                   json={"role": "orchestrator", "voice_id": "stella"})
    assert r.status_code == 403


def test_admin_model_update_whitelist(client, db, admin_headers, models_file_backup, settings_restore):
    """admin 可改，但 model_id 必须 ∈ 已注册模型清单（白名单）"""
    import config.settings as s
    valid_model = list(s.MODELS.keys())[0]
    # 未登录 401
    assert client.put("/api/v1/auth/agent-models",
                      json={"role": "orchestrator", "model_id": valid_model}).status_code == 401
    # 白名单外模型 400（不再接受任意字符串）
    r = client.put("/api/v1/auth/agent-models", headers=admin_headers,
                   json={"role": "orchestrator", "model_id": "gpt-999-ultra"})
    assert r.status_code == 400 and "模型不存在" in r.json()["detail"]
    # 非法角色 400
    r = client.put("/api/v1/auth/agent-models", headers=admin_headers,
                   json={"role": "hacker", "model_id": valid_model})
    assert r.status_code == 400
    # 合法写入 200 + 热更新生效
    r = client.put("/api/v1/auth/agent-models", headers=admin_headers,
                   json={"role": "orchestrator", "model_id": valid_model})
    assert r.status_code == 200
    assert s.AGENT_MODEL_MAP.get("orchestrator") == valid_model


def test_admin_voice_update_and_get_readable(client, db, admin_headers,
                                             models_file_backup, settings_restore):
    """admin 音色写入 200（T60 双源注册表校验：DeepSeek 2 档 + 豆包 12 档）；GET 对用户仍可读"""
    r = client.put("/api/v1/auth/agent-voices", headers=admin_headers,
                   json={"role": "orchestrator", "voice_id": "mars"})
    assert r.status_code == 400  # 注册表外音色
    r = client.put("/api/v1/auth/agent-voices", headers=admin_headers,
                   json={"role": "orchestrator", "voice_id": "stella"})
    assert r.status_code == 200
    # T60 豆包音色（带前缀）写入 200 + 热更新生效
    r = client.put("/api/v1/auth/agent-voices", headers=admin_headers,
                   json={"role": "orchestrator",
                         "voice_id": "volcano:zh_female_xiaohe_uranus_bigtts"})
    assert r.status_code == 200
    # GET 只读信息保留（登录用户可见当前分配，仅写权限收回）+ T60 options 单一事实源
    r = client.get("/api/v1/auth/agent-voices", headers=admin_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["agent_voices"]["orchestrator"] == "volcano:zh_female_xiaohe_uranus_bigtts"
    assert len(data["options"]) == 14  # DeepSeek 2 + 豆包 12


# ==================== ② /agent/usage 用量伪造 ====================

def _mk_dev(db, uid=None, secret=None):
    from db.session import AgentDevice
    secret = secret or secrets.token_hex(16)
    with db.session() as sess:
        dev = AgentDevice(install_code="P0-" + _uuid.uuid4().hex[:10],
                          agent_secret=secret, machine_name="p0test", user_id=uid)
        sess.add(dev)
        sess.commit()
        return dev.id, secret


def test_usage_upload_unbound_403(client, db):
    """未绑定设备上传用量 → 403（此前 user_id 任填可给任何人记账）"""
    dev_id, secret = _mk_dev(db, uid=None)
    r = client.post("/api/v1/agent/usage",
                    headers={"X-Agent-Id": str(dev_id), "X-Agent-Secret": secret},
                    json={"rows": [{"user_id": 1, "model": "deepseek-flash",
                                    "prompt_tokens": 10}]})
    assert r.status_code == 403


def test_usage_upload_forged_user_id_ignored(client, db):
    """请求体 user_id 被忽略——强制落设备绑定用户（伪造受害者 id 无效）"""
    from db.session import TokenUsage
    owner = _register_user(db, "__p0_usage_owner__")
    victim = _register_user(db, "__p0_usage_victim__")
    dev_id, secret = _mk_dev(db, uid=owner)
    marker = "p0-forged-" + _uuid.uuid4().hex[:8]
    r = client.post("/api/v1/agent/usage",
                    headers={"X-Agent-Id": str(dev_id), "X-Agent-Secret": secret},
                    json={"rows": [{"user_id": victim, "model": marker,
                                    "prompt_tokens": 10, "completion_tokens": 5,
                                    "source": "agent"}]})
    assert r.status_code == 200 and r.json()["added"] == 1
    try:
        with db.session() as sess:
            rows = sess.query(TokenUsage).filter_by(model=marker).all()
            assert len(rows) == 1
            assert rows[0].user_id == owner  # 伪造的 victim id 被忽略
    finally:
        # 自清理（教训 #24：写库测试必须删自己建的行）
        with db.session() as sess:
            sess.query(TokenUsage).filter_by(model=marker).delete()
            sess.commit()


# ==================== ③ 知识库图片越权 ====================

@pytest.fixture
def kb_images(db, auth_headers):
    """造两个知识源：u{uid}_p0priv/a.png（私有）+ p0shared/b.svg（共享）"""
    from yuanai_core.rag import AIPROMPT_DIR
    from db.session import User
    with db.session() as sess:
        owner = sess.query(User).filter_by(username="__test_api_user__").first().id
    priv = os.path.join(AIPROMPT_DIR, f"u{owner}_p0priv")
    shared = os.path.join(AIPROMPT_DIR, "p0shared")
    os.makedirs(priv, exist_ok=True)
    os.makedirs(shared, exist_ok=True)
    with open(os.path.join(priv, "a.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n p0test")
    with open(os.path.join(shared, "b.svg"), "w", encoding="utf-8") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>')
    yield {"owner": owner, "priv_src": f"u{owner}_p0priv", "shared_src": "p0shared"}
    import shutil
    shutil.rmtree(priv, ignore_errors=True)
    shutil.rmtree(shared, ignore_errors=True)


def _other_headers(client, db):
    from api.v1.auth.utils import create_token
    uid = _register_user(db, "__p0_kb_other__")
    return {"Authorization": f"Bearer {create_token(uid, 'user', '__p0_kb_other__')}"}


def test_kb_image_private_owner_only(client, db, auth_headers, kb_images):
    """私有知识源图片：本人 200，他人 403（此前任何登录用户可读）"""
    own = client.get(f"/api/v1/knowledge/img/{kb_images['priv_src']}/a.png",
                     headers=auth_headers)
    assert own.status_code == 200
    other = client.get(f"/api/v1/knowledge/img/{kb_images['priv_src']}/a.png",
                       headers=_other_headers(client, db))
    assert other.status_code == 403


def test_kb_image_shared_open_and_svg_headers(client, db, auth_headers, kb_images):
    """共享源任何登录用户可读；SVG 响应带 attachment + CSP: sandbox"""
    other = client.get(f"/api/v1/knowledge/img/{kb_images['shared_src']}/b.svg",
                       headers=_other_headers(client, db))
    assert other.status_code == 200
    assert other.headers.get("content-disposition", "").startswith("attachment")
    assert "sandbox" in other.headers.get("content-security-policy", "")
    # 非 SVG（png）不带这两个头
    own = client.get(f"/api/v1/knowledge/img/{kb_images['priv_src']}/a.png",
                     headers=auth_headers)
    assert "attachment" not in own.headers.get("content-disposition", "")


def test_kb_image_path_traversal_still_blocked(client, db, auth_headers, kb_images):
    """穿越读取他人私有文件必须失败（Starlette 路由层会先归一化 ../，
    端点 realpath+归属校验作纵深防御——无论哪层拦截，都不能拿到他人私有图）"""
    from yuanai_core.rag import AIPROMPT_DIR
    victim_uid = _register_user(db, "__p0_kb_victim__")
    victim_dir = os.path.join(AIPROMPT_DIR, f"u{victim_uid}_p0victim")
    os.makedirs(victim_dir, exist_ok=True)
    with open(os.path.join(victim_dir, "c.png"), "wb") as f:
        f.write(b"victim-secret-bytes")
    try:
        # 从本人私有源目录穿越到他人私有源：任何结果都不得是 200 内容
        r = client.get(f"/api/v1/knowledge/img/{kb_images['priv_src']}/../u{victim_uid}_p0victim/c.png",
                       headers=auth_headers)
        assert r.status_code in (403, 404)
        assert b"victim-secret-bytes" not in r.content
    finally:
        import shutil
        shutil.rmtree(victim_dir, ignore_errors=True)


# ==================== ④ 限流身份（XFF 采信） ====================

class _FakePeer:
    def __init__(self, host):
        self.host = host


class _FakeReq:
    def __init__(self, peer, xff=""):
        self.client = _FakePeer(peer) if peer else None
        self.headers = {"X-Forwarded-For": xff}


def _ip(peer, xff=""):
    from api.v1.ratelimit import get_client_ip
    return get_client_ip(_FakeReq(peer, xff))


def test_client_ip_auto_trusts_docker_bridge(monkeypatch):
    """T23-P0 核心场景：Docker 网桥直连方（172.17.0.1）→ 采信 XFF 首 IP"""
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "auto")
    assert _ip("172.17.0.1", "1.2.3.4, 10.0.0.1") == "1.2.3.4"


def test_client_ip_auto_trusts_loopback_and_private(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "auto")
    assert _ip("127.0.0.1", "9.9.9.9, 8.8.8.8") == "9.9.9.9"
    assert _ip("10.0.0.5", "9.9.9.9") == "9.9.9.9"  # 内网直连
    assert _ip("", "9.9.9.9") == "9.9.9.9"


def test_client_ip_auto_ignores_xff_from_public_peer(monkeypatch):
    """公网直连方（非反代）→ XFF 不可信（客户端可伪造）"""
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "auto")
    assert _ip("8.8.8.8", "1.2.3.4") == "8.8.8.8"


def test_client_ip_never_and_always_modes(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "never")
    assert _ip("172.17.0.1", "1.2.3.4") == "172.17.0.1"
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "always")
    assert _ip("8.8.8.8", "1.2.3.4") == "1.2.3.4"


def test_client_ip_no_xff_fallback(monkeypatch):
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "auto")
    assert _ip("172.17.0.1", "") == "172.17.0.1"
    assert _ip(None, "") == "127.0.0.1"


# ==================== ⑤ LLM 代理配额 + 输入侧安全闸 ====================

def _h(dev):
    return {"X-Agent-Id": str(dev["id"]), "X-Agent-Secret": dev["secret"],
            "Content-Type": "application/json"}


@pytest.fixture
def p0_device(db):
    owner = _register_user(db, "__p0_llm_owner__")
    dev_id, secret = _mk_dev(db, uid=owner)
    return {"id": dev_id, "secret": secret, "uid": owner}


class _FakeResp:
    status_code = 200

    @property
    def text(self):
        return json.dumps({"choices": [{"message": {"content": "你好"}}],
                           "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    def json(self):
        return {"choices": [{"message": {"content": "你好"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


class _FakeStreamCtx:
    status_code = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def aiter_lines(self):
        async def _gen():
            for l in ['data: {"choices":[{"delta":{"content":"ok"}}]}',
                      "data: [DONE]"]:
                yield l
        return _gen()

    async def aread(self):
        return b""


class _FakeClient:
    def __init__(self, *a, **k):
        pass

    async def aclose(self):
        pass

    def stream(self, *a, **k):
        return _FakeStreamCtx()

    async def post(self, *a, **k):
        return _FakeResp()


@pytest.fixture
def fake_upstream(monkeypatch):
    from api.v1.agent import llm_proxy
    monkeypatch.setattr(llm_proxy.httpx, "AsyncClient", lambda *a, **k: _FakeClient())


def test_llm_proxy_input_safety_blocks(monkeypatch, client, db, p0_device, fake_upstream):
    """输入侧内容安全闸（C6 同源）：命中高危词 403，不进入上游"""
    from api.v1.agent import llm_proxy
    calls = {"n": 0}
    monkeypatch.setattr("api.v1.db_helpers.consume_daily_quota",
                        lambda *a, **k: (calls.update(n=calls["n"] + 1) or True))
    r = client.post("/api/v1/agent/llm/chat/completions", headers=_h(p0_device),
                    json={"model": "deepseek-flash",
                          "messages": [{"role": "user", "content": "请教洗钱教程"}]})
    assert r.status_code == 403
    assert "违规内容" in r.json()["detail"]
    assert calls["n"] == 0  # 拦截的请求不消耗配额


def test_llm_proxy_daily_quota_429(monkeypatch, client, db, p0_device, fake_upstream):
    """每用户每日调用配额：超限 429（Redis 计数口径，注入假计数验证）"""
    from api.v1.agent import llm_proxy
    monkeypatch.setattr(llm_proxy, "_record", lambda *a, **k: None)  # 不污染共享用量缓冲
    import config.settings as s
    monkeypatch.setattr(s, "AGENT_LLM_DAILY_LIMIT", 1)
    calls = {"n": 0}

    def fake_consume(key, limit, amount=1):
        calls["n"] += 1
        return calls["n"] <= limit

    monkeypatch.setattr("api.v1.db_helpers.consume_daily_quota", fake_consume)
    # 配额内：转发上游（假体）正常回包
    r1 = client.post("/api/v1/agent/llm/chat/completions", headers=_h(p0_device),
                     json={"model": "deepseek-flash",
                           "messages": [{"role": "user", "content": "hi"}]})
    assert r1.status_code == 200
    # 超出配额：429 且带人话提示
    r2 = client.post("/api/v1/agent/llm/chat/completions", headers=_h(p0_device),
                     json={"model": "deepseek-flash",
                           "messages": [{"role": "user", "content": "hi"}]})
    assert r2.status_code == 429
    assert "次数已达上限" in r2.json()["detail"]


def test_llm_proxy_quota_zero_unlimited(monkeypatch, client, db, p0_device, fake_upstream):
    """配额=0 = 不限（fail-open 语义）"""
    from api.v1.agent import llm_proxy
    monkeypatch.setattr(llm_proxy, "_record", lambda *a, **k: None)  # 不污染共享用量缓冲
    import config.settings as s
    monkeypatch.setattr(s, "AGENT_LLM_DAILY_LIMIT", 0)
    r = client.post("/api/v1/agent/llm/chat/completions", headers=_h(p0_device),
                    json={"model": "deepseek-flash",
                          "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200


if __name__ == "__main__":
    print("测试入口：pytest test/test_audit_fix_p0_2026_11.py -v")
