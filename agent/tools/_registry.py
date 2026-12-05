"""Agent 专用工具模块静态注册清单（打包兼容，2026-10-17）

与 yuanai_core/tools/_registry.py 同构：PyInstaller 静态追踪字面量 import；
frozen（exe）模式 __init__ 只走本清单，开发模式 os.walk 补扫 + 未登记告警。
新增专用工具模块：在此登记一行即可，spec 无需改动。

T42 C2（2026-12-05）：selenium_tools/browser_info_tools/audit_tools 退役，
换 browser_tools（core 生命周期 + perception 结构化感知）。
"""
from agent.tools import (  # noqa: F401
    browser_tools,
    claude_delegate,
    cookie_tools,
    monitor_tools,
)
from agent.tools.browser_tools import core as browser_core  # noqa: F401
from agent.tools.browser_tools import perception as browser_perception  # noqa: F401

TOOL_MODULES = [
    browser_tools,
    browser_core,
    browser_perception,
    claude_delegate,
    cookie_tools,
    monitor_tools,
]
