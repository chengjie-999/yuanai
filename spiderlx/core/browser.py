"""Playwright 浏览器业务包装类（T42 C1 2026-12-05：Selenium 退役换芯）

原 MyWebBrowser（spiderlx/auto/web/selenium/main.py，用户早期自研框架的
Selenium 业务层）的同义 Playwright 迁移：接口形状保留（website_info /
open_website / use_cookies / get_cookies / refresh），browser_manager 与
上层 LLM 工具（agent/tools/browser_tools/）零改动迁移。

driver 属性 = page 对象（兼容旧代码 shape，上层不直接摸 driver 细节）；
Cookie 存档与 selenium 时代同一 JSON 文件（读取兼容 expiry 旧字段）。
"""
import logging
import random
import time

from spiderlx.core.save.urls import get_urls
from spiderlx.anti.cookie.core import local_cookies
from spiderlx.anti.cookie.playwright import save_cookies

logger = logging.getLogger(__name__)

# selenium 时代存档字段 → Playwright 字段：expiry(int)→expires(float)；
# sameSite 大小写与枚举双兼容
_SAME_SITE = {"Strict": "Strict", "Lax": "Lax", "None": "None",
              "strict": "Strict", "lax": "Lax", "no_restriction": "None"}


def _legacy_cookies_to_playwright(cookies):
    """早期 selenium 存档格式的 cookie 列表 → Playwright add_cookies 格式
    （expiry→expires；无 name/value 项丢弃；非法项跳过不致命）"""
    out = []
    for c in cookies or []:
        if not isinstance(c, dict) or "name" not in c or "value" not in c:
            continue
        item = {"name": str(c["name"]), "value": str(c["value"])}
        if c.get("domain"):
            item["domain"] = str(c["domain"])
        if c.get("path"):
            item["path"] = str(c["path"])
        expiry = c.get("expiry") or c.get("expires")
        if expiry is not None and float(expiry) != -1:
            item["expires"] = float(expiry)
        if c.get("sameSite") in _SAME_SITE:
            item["sameSite"] = _SAME_SITE[c["sameSite"]]
        out.append(item)
    return out


class PlaywrightBrowser:
    """页面业务操作类：依赖外部传入的 page/context/browser，
    负责页面访问、Cookie、页面控制（MyWebBrowser 同义）"""

    def __init__(self, page, context, browser):
        self.driver = page  # 兼容旧接口形状：driver=页面对象
        self.page = page
        self.context = context
        self.browser = browser
        self.website_info = {}
        self.current_website_name = None
        self.target_url = None
        self._load_website_info()

    def _load_website_info(self):
        """加载配置网站信息（数据库优先，空库自动导入硬编码清单）"""
        try:
            _urls = get_urls()
            self.website_info = {i: item["name"] for i, item in enumerate(_urls)}
            logger.info("网站信息加载完成: %s", self.website_info)
        except Exception as e:
            logger.warning("网站信息加载失败: %s", e)

    def open_website(self, code=None, name=None, url=None):
        """打开指定网站（code 编号 / name 名称 / url 自定义，三选一）"""
        _urls = get_urls()
        if self.page.is_closed():
            raise RuntimeError("浏览器未初始化")

        if code is not None:
            code = int(code)
            if code not in self.website_info:
                raise ValueError(f"无效网站编号：{code}")
            self.current_website_name = self.website_info[code]
            self.target_url = _urls[code]["url"][0]
        elif name:
            for item in _urls:
                if item["name"] == name:
                    self.current_website_name = name
                    self.target_url = item["url"][0]
                    break
            if not self.target_url:
                raise ValueError(f"未找到网站：{name}")
        elif url:
            self.current_website_name = "未命名网站"
            self.target_url = url
        else:
            raise ValueError("必须传入 code / name / url")

        logger.info("访问：%s | %s", self.current_website_name, self.target_url)
        self.page.goto(self.target_url)
        return self.current_website_name, self.target_url

    def use_cookies(self):
        """加载本地存档 Cookie 到浏览器上下文（无存档返回 False——工具层
        提示用户手动登录后 save_cookies）；存档兼容 selenium 时代字段"""
        cookies = local_cookies(self.current_website_name)
        if not cookies:
            return False
        try:
            self.context.add_cookies(_legacy_cookies_to_playwright(cookies))
        except Exception as e:
            # 跨域 cookie 添加失败不致命——能用的继续用
            logger.warning("Cookie 添加异常: %s", e)
        time.sleep(random.randint(3, 5))
        self.page.goto(self.target_url)
        return True

    def get_cookies(self):
        """保存当前上下文 Cookie 到本地存档（playwright 格式 JSON）"""
        save_cookies(self.context, self.current_website_name)
        return True

    def refresh(self):
        """刷新当前页面"""
        self.page.reload()
        return True
