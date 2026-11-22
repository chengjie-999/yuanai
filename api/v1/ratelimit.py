"""
API 全局限流模块 — 基于 Redis + 内存降级

用法：
  from api.v1.ratelimit import RateLimiter

  # 默认：每 IP 每 60s 最多 60 次
  limiter = RateLimiter("api", max_requests=60, window=60)

  # 在路由中：
  @router.get("/xxx")
  def handler(request: Request):
      limiter.check(request)  # 超限抛出 AppError(429)
      ...
"""

import os
import time
import logging
from collections import defaultdict

logger = logging.getLogger(__name__)

# 测试环境豁免限流（pytest 连跑登录会触发 5次/60s 429）；生产永不设置。
# 每次 check 动态读取（模块常量会在全量测试会话中被其它文件抢先 import 固化）


def _rate_limit_disabled() -> bool:
    return os.getenv("RATE_LIMIT_DISABLED", "") == "1"


class RateLimiter:
    """Redis 优先、内存降级的速率限制器"""

    def __init__(self, name: str, max_requests: int = 60, window: int = 60):
        """
        Args:
            name: 限流规则名称（用于 Redis key 前缀）
            max_requests: 时间窗口内最大请求数
            window: 时间窗口（秒）
        """
        self.name = name
        self.max_requests = max_requests
        self.window = window
        self._fallback: dict[str, list[float]] = defaultdict(list)

    def _redis_key(self, identifier: str) -> str:
        return f"ratelimit:{self.name}:{identifier}"

    def check(self, identifier: str) -> None:
        """
        检查是否超限，超限抛出 AppError(429)。

        Args:
            identifier: 限流标识（通常为 IP 地址）
        """
        from api.v1.exceptions import AppError
        if _rate_limit_disabled():
            return
        now = time.time()
        try:
            from db.redis_client import get_redis
            rds = get_redis()
            key = self._redis_key(identifier)
            count = rds.incr(key)
            if count == 1:
                rds.expire(key, self.window)
            if count > self.max_requests:
                raise AppError(
                    429,
                    f"请求过于频繁，请 {self.window} 秒后重试（{self.max_requests}次/{self.window}秒）",
                )
        except AppError:
            raise
        except Exception:
            # Redis 不可用时退回到进程内存（不跨实例共享）
            self._check_fallback(identifier, now)

    def _check_fallback(self, identifier: str, now: float) -> None:
        from api.v1.exceptions import AppError
        attempts = self._fallback[identifier]
        # 清理过期记录
        attempts[:] = [t for t in attempts if now - t < self.window]
        if len(attempts) >= self.max_requests:
            raise AppError(
                429,
                f"请求过于频繁，请 {self.window} 秒后重试",
            )
        attempts.append(now)
        # 定期清理过期 key 防止内存泄漏
        if len(self._fallback) > 10000:
            self._cleanup_fallback(now)

    def _cleanup_fallback(self, now: float) -> None:
        """清理过期的内存 fallback 记录"""
        expired = [
            k for k, v in self._fallback.items()
            if not any(now - t < self.window for t in v)
        ]
        for k in expired:
            del self._fallback[k]


# ===================== 预置限流器 =====================

# 通用 API（60次/60秒）
api_limiter = RateLimiter("api", max_requests=60, window=60)

# 登录/注册等敏感操作（5次/60秒）
auth_limiter = RateLimiter("auth", max_requests=5, window=60)

# 文件上传（10次/60秒）
upload_limiter = RateLimiter("upload", max_requests=10, window=60)


def _is_internal_ip(ip: str) -> bool:
    """内网/容器/回环地址判定（Docker 网桥 172.17.0.1 等私有网段也在内）——
    只有内网直连方才可能是反代，其 XFF 可信"""
    try:
        import ipaddress
        a = ipaddress.ip_address(ip)
        return a.is_loopback or a.is_private or a.is_link_local
    except ValueError:
        return False


def get_client_ip(request) -> str:
    """从 Request 提取客户端 IP。

    2026-10-19 加固：此前无条件取 X-Forwarded-For 第一段——该头由 Nginx
    （$proxy_add_x_forwarded_for）追加，客户端可伪造任意值绕过限流/登录锁定。
    改为：仅当直连方是可信反代（本机回环）时才信任 XFF 的真实客户端段，
    否则用直连 IP。

    T23-P0（2026-11-22）扩展：Docker 部署下 Nginx 在另一容器，直连方是
    网桥网关（172.17.0.1）非回环——此前判定不采信 XFF，全站共用一个
    内网 IP 桶（限流/登录锁定形同虚设）。现在「内网/回环直连方」都采信
    XFF（公网直连场景 XFF 依旧不可信——伪造方是公网地址进不了此分支）；
    TRUST_PROXY_HEADERS 开关：1/always=始终采信、0/never=永不采信、
    auto（默认）=仅内网直连方采信。
    """
    mode = os.getenv("TRUST_PROXY_HEADERS", "auto").strip().lower()
    client_ip = ""
    if hasattr(request, "client") and request.client:
        client_ip = request.client.host or ""
    forwarded = request.headers.get("X-Forwarded-For", "")
    trust = False
    if mode in ("1", "true", "always"):
        trust = True
    elif mode in ("0", "false", "never"):
        trust = False
    else:  # auto：内网/回环直连方（本机 Nginx 或 Docker 网桥反代）采信 XFF
        trust = not client_ip or _is_internal_ip(client_ip)
    if forwarded and trust:
        return forwarded.split(",")[0].strip()
    if client_ip:
        return client_ip
    return "127.0.0.1"
