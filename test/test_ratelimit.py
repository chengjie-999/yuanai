"""
限流器单元测试 — 使用内存 fallback（不依赖 Redis）
"""
import time
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import pytest
from api.v1.ratelimit import RateLimiter, get_client_ip


class TestRateLimiter:
    """RateLimiter 基础功能（内存 fallback 模式）"""

    @pytest.fixture(autouse=True)
    def _force_memory_fallback(self, monkeypatch):
        """本类测真实限流行为：临时关闭测试豁免 + 强制内存 fallback
        （本地 Redis 可达时计数器跨测试/跨进程残留，60s TTL 会污染断言）。
        注意不能用模块级 os.environ——pytest 收集期导入会污染整个会话其它文件。"""
        monkeypatch.delenv("RATE_LIMIT_DISABLED", raising=False)
        monkeypatch.setattr("db.redis_client.get_redis", lambda: None)

    def test_allows_requests_within_limit(self):
        limiter = RateLimiter("test", max_requests=3, window=60)
        # 前 3 次不应抛出异常
        limiter.check("127.0.0.1")
        limiter.check("127.0.0.1")
        limiter.check("127.0.0.1")

    def test_blocks_when_over_limit(self):
        limiter = RateLimiter("test", max_requests=2, window=60)
        limiter.check("10.0.0.1")
        limiter.check("10.0.0.1")
        with pytest.raises(Exception) as exc:
            limiter.check("10.0.0.1")
        assert exc.value.status_code == 429

    def test_different_ips_independent(self):
        limiter = RateLimiter("test", max_requests=2, window=60)
        # IP A 用满
        limiter.check("192.168.1.1")
        limiter.check("192.168.1.1")
        # IP B 不应受影响
        limiter.check("192.168.1.2")
        limiter.check("192.168.1.2")

    def test_window_expiry(self):
        """时间窗口过期后计数应重置"""
        limiter = RateLimiter("test", max_requests=2, window=1)  # 1 秒窗口
        limiter.check("10.0.0.2")
        limiter.check("10.0.0.2")
        # 等待窗口过期
        time.sleep(1.1)
        # 应该可以再次请求
        limiter.check("10.0.0.2")

    def test_fallback_cleanup(self):
        """大量 IP 时清理过期记录"""
        limiter = RateLimiter("test", max_requests=1, window=0)  # 0 秒窗口
        for i in range(200):
            limiter.check(f"10.0.{i // 256}.{i % 256}")
        # 不应内存泄漏（cleanup 在 >10000 条时触发，这里验证不崩溃）


class TestGetClientIP:
    """IP 提取"""

    def test_x_forwarded_for(self):
        """2026-10-19 加固：仅直连方是回环（可信反代）时信任 XFF"""
        from fastapi import Request
        from unittest.mock import MagicMock
        mock_req = MagicMock(spec=Request)
        mock_req.headers = {"X-Forwarded-For": "1.2.3.4, 5.6.7.8"}
        mock_req.client.host = "127.0.0.1"  # Nginx 同机反代
        assert get_client_ip(mock_req) == "1.2.3.4"

    def test_x_forwarded_for_spoofed(self):
        """直连方非可信反代（真公网 IP）→ 忽略可伪造的 XFF，取直连 IP。
        2026-11-22 注意：Python is_private 把 203.0.113.9 等文档段（TEST-NET-3）
        也归为私有——现实中不可路由、作「公网伪造方」前提不成立，改用 8.8.8.8"""
        from fastapi import Request
        from unittest.mock import MagicMock
        mock_req = MagicMock(spec=Request)
        mock_req.headers = {"X-Forwarded-For": "1.2.3.4"}
        mock_req.client.host = "8.8.8.8"
        assert get_client_ip(mock_req) == "8.8.8.8"

    def test_client_host(self):
        from fastapi import Request
        from unittest.mock import MagicMock
        mock_req = MagicMock(spec=Request)
        mock_req.headers = {}
        mock_req.client.host = "9.9.9.9"
        assert get_client_ip(mock_req) == "9.9.9.9"


class TestPresetLimiters:
    """预置限流器配置"""

    def test_api_limiter(self):
        from api.v1.ratelimit import api_limiter
        assert api_limiter.max_requests == 60
        assert api_limiter.window == 60

    def test_auth_limiter(self):
        from api.v1.ratelimit import auth_limiter
        assert auth_limiter.max_requests == 5
        assert auth_limiter.window == 60

    def test_upload_limiter(self):
        from api.v1.ratelimit import upload_limiter
        assert upload_limiter.max_requests == 10
        assert upload_limiter.window == 60
