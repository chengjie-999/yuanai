"""工具层异常分类 — 区分可重试错误和致命错误，让 Agent 能做出合理决策

T42 C2（2026-12-05）：selenium 异常 → Playwright 异常换芯。Playwright 异常
只有一层（playwright.sync_api.Error / TimeoutError），细分类走消息关键词。
"""
from playwright.sync_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
)

# 可重试：等待类错误（超时、元素暂时不可见/被遮挡/未挂载）——重试或先 snapshot 再看
_RETRYABLE_MARKERS = (
    "timeout",                    # 等待超时（含 PlaywrightTimeoutError 默认消息）
    "intercepts pointer",         # 点击被遮挡
    "is not attached",            # 元素已脱离 DOM（页面在动）
    "not visible",                # 元素不可见
    "not enabled",                # 元素被禁用
    "not editable",               # 元素不可编辑
    "waiting for",                # 等待条件未满足
    "resolved to",                # 定位到多个元素
)

# 致命：会话/窗口/浏览器已死——必须重启浏览器
_FATAL_MARKERS = (
    "target closed",              # 页面/标签页被关
    "browser has been closed",    # 浏览器进程死了
    "has been closed",            # 会话级关闭
    "protocol error",             # 连接协议错误（上下文失效）
)


def classify_error(e: Exception, context: str = "") -> str:
    """分类异常并返回带标签的错误消息"""
    msg = str(e) or type(e).__name__
    _lower = msg.lower()

    if isinstance(e, PlaywrightTimeoutError) or any(m in _lower for m in _RETRYABLE_MARKERS):
        tag = "❌ [可重试]"
    elif isinstance(e, ValueError):
        tag = "❌ [参数错误]"
    elif isinstance(e, PlaywrightError) and any(m in _lower for m in _FATAL_MARKERS):
        tag = "❌ [致命]"
    elif isinstance(e, PlaywrightError):
        tag = "❌ [致命] 浏览器驱动异常:"
    else:
        tag = "❌"

    if context:
        return f"{tag} {context}：{msg}"
    return f"{tag} {msg}"
