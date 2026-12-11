# -*- coding: utf-8 -*-
"""T66-4（2026-12-11）统一异常体测试：{code, detail, request_id} 四来源 + 422 明细 + X-Request-Id

运行：pytest test/test_unified_errors.py -v
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.stdout.reconfigure(encoding='utf-8')


def test_middleware_401_has_request_id(client):
    """中间件直返 401 带 request_id（与统一异常体同口径）"""
    resp = client.get("/api/v1/data/datasets")
    assert resp.status_code == 401
    body = resp.json()
    assert body["detail"] == "未提供 token"
    assert body.get("request_id"), "401 应带 request_id"


def test_validation_422_unified_body(client):
    """422 统一体：detail 人话 + errors 字段级明细 + request_id"""
    resp = client.post("/api/v1/auth/login", json={})
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == 422
    assert body["detail"] == "请求参数校验失败"
    assert body.get("request_id")
    locs = [tuple(e["loc"]) for e in body["errors"]]
    assert ("body", "username") in locs and ("body", "password") in locs
    assert all(e["msg"] for e in body["errors"])


def test_http_exception_404_unified_body(client):
    """公开路径下 404（HTTPException）同统一体"""
    resp = client.get("/api/v1/share/not-exist-xyz")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == 404
    assert body["detail"]
    assert body.get("request_id")


def test_x_request_id_header_on_all_responses(client):
    """所有响应（含 4xx）带 X-Request-Id 头，且与 body request_id 一致"""
    ok = client.get("/")
    assert ok.headers.get("x-request-id")
    bad = client.get("/api/v1/data/datasets")
    assert bad.headers.get("x-request-id") == bad.json().get("request_id")


def test_unhandled_500_unified_body_no_leak(client):
    """兜底 500：统一体 + 人话，不泄露内部异常信息

    （测试路由挂 /health/ 前缀下——公开白名单放行鉴权中间件，且 health 是
    精确路由，子路径不冲突）"""
    from fastapi import APIRouter
    from api.main import app

    boom = APIRouter()

    @boom.get("/health/_t66_boom_test")
    def _boom():
        raise RuntimeError("secret-internal-detail-xyz")

    app.include_router(boom)
    # TestClient 默认 raise_server_exceptions=True 会把 500 异常 re-raise——
    # 自建关闭该选项的 client 验证兜底 handler 的响应体
    from fastapi.testclient import TestClient
    quiet_client = TestClient(app, raise_server_exceptions=False)
    try:
        resp = quiet_client.get("/health/_t66_boom_test")
        assert resp.status_code == 500
        body = resp.json()
        assert body["code"] == 500
        assert body.get("request_id")
        assert "secret-internal-detail-xyz" not in body["detail"]
        assert body["detail"] == "服务器内部错误，请稍后重试"
    finally:
        app.routes.remove(next(r for r in app.routes if getattr(r, "path", "") == "/health/_t66_boom_test"))


def test_orjson_normal_response_utf8(client):
    """orjson 默认响应类：中文正常、结构不变"""
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json() == {"message": "小元AI API 运行中"}


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
