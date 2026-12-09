# -*- coding: utf-8 -*-
"""项目名校验（T56，2026-12-09）：项目=文件夹名，云端 API 与机器侧共用一份口径。

云边双守：API 层先拦（fail fast，不 round-trip 本机）；机器侧 ensure_project
再拦（远程可触达的通道必须在本机侧拦一道，不依赖云端——T37-C1 validate_target
同款纪律）。云边共用 yuanai_core.pure（Agent exe 随包分发，与 agent_remote 同源）。
"""

import re

# Windows 文件/文件夹名非法字符（<>:"/\|?*）+ 控制字符
_ILLEGAL_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Windows 保留设备名（CON/PRN/AUX/NUL/COM1-9/LPT1-9，大小写不敏感，
# 含扩展名形态如 CON.txt——只比主文件名段）
_RESERVED = ({"con", "prn", "aux", "nul"}
             | {f"com{i}" for i in range(1, 10)}
             | {f"lpt{i}" for i in range(1, 10)})

MAX_LEN = 64  # 与 projects.name String(64) 对齐


def validate_project_name(name: str) -> str:
    """校验并规范化项目名；不合法抛 ValueError（人话中文）。

    返回 strip 后的名字。"""
    n = str(name or "").strip()
    if not n:
        raise ValueError("项目名不能为空")
    if len(n) > MAX_LEN:
        raise ValueError(f"项目名不能超过 {MAX_LEN} 个字符")
    if _ILLEGAL_RE.search(n):
        raise ValueError('项目名不能包含 < > : " / \\ | ? * 或控制字符')
    if n in (".", ".."):
        raise ValueError("项目名不合法")
    if n.split(".")[0].lower() in _RESERVED:
        raise ValueError("项目名是系统保留名，请换一个")
    if n.endswith((" ", ".")):
        raise ValueError("项目名不能以空格或点结尾")
    return n
