"""浏览器工具包（T42 C2 2026-12-05）

core.py —— 生命周期 12 工具（selenium_tools + browser_info_tools 同义迁移）
perception.py —— 结构化感知四件套（snapshot/click/type/wait_for，ref 精确操作）
"""
from agent.tools.browser_tools import core  # noqa: F401
from agent.tools.browser_tools import perception  # noqa: F401
