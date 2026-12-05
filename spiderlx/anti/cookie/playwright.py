"""Playwright Cookie 存档（T42 C1 2026-12-05）

读取与 selenium 时代存档同一 JSON 文件（local_cookies 单事实源）；
保存=当前上下文 cookies 直写。手动登录场景（get_cookie 的 input 交互）
已随 selenium 退役删除——无头工具层不允许 input 阻塞。
"""
import json
import os

from spiderlx.anti.cookie.core import local_cookies
from utils.data_path import root_path


def cookie_file(name: str) -> str:
    """存档路径（与 local_cookies 同口径：data/web_cookie/【名称】cookies.json）"""
    return os.path.join(root_path(), "data", "web_cookie", f"【{name}】cookies.json")


def load_cookies(name: str):
    """读本地存档 cookie（无文件返回 None）——anti.cookie.core.local_cookies 同源"""
    return local_cookies(name)


def save_cookies(context, name: str) -> bool:
    """把当前浏览器上下文 cookie 存档为 JSON（playwright 格式）"""
    cookies = context.cookies()
    path = cookie_file(name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cookies, f, ensure_ascii=False, indent=2)
    return True
