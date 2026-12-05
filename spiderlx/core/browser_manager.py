"""Playwright 浏览器管理器（T42 C1 2026-12-05：Selenium 退役换芯）

统一管理浏览器生命周期，带健康检查与线程安全（单例）。
接口形状保留（start/stop/get_driver/set_browser/running/current_url/
current_title/screenshot/screenshot_cdp）——上层 LLM 工具
（agent/tools/browser_tools/）与调用点零改动迁移。

底座：Playwright 同步 API + 系统 Chrome（channel="chrome"，exe 不捆绑
浏览器二进制、零镜像下载；无系统 Chrome → 人话提示安装）。反检测吸收
spiderlx 原型全套（随机 UA / init script / 反自动化标识）。
线程模型：Playwright 同步 API 阻塞调用——沿用现状 asyncio.to_thread
调用链（run_automation 已是），管理器自身保持锁 + 健康检查。
"""
import atexit
import base64
import logging
import threading

logger = logging.getLogger(__name__)

try:
    from playwright.sync_api import sync_playwright
    _PLAYWRIGHT_READY = True
except ImportError as e:
    _PLAYWRIGHT_READY = False
    logger.warning("Playwright 不可用: %s", e)

try:
    from spiderlx.core.browser import PlaywrightBrowser
except ImportError as e:
    PlaywrightBrowser = None
    logger.warning("浏览器包装类不可用: %s", e)

# 反检测 init script（导航前注入）：anti/cdp 脚本 + Playwright 自动化标识清除
try:
    from spiderlx.anti.cdp import get_anti_detect_script
    _INIT_SCRIPT = get_anti_detect_script() + "\ndelete window.__playwright_evaluation_script__;"
except ImportError:
    _INIT_SCRIPT = "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});\ndelete window.__playwright_evaluation_script__;"

try:
    from spiderlx.anti.ua import get_random_ua
except ImportError:
    def get_random_ua() -> str:
        return ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36")


class BrowserManager:
    """浏览器管理器（单例），统一管理浏览器生命周期，带健康检查与线程安全"""

    _instance = None
    _singleton_lock = threading.Lock()
    _atexit_registered = False

    def __new__(cls):
        if cls._instance is None:
            with cls._singleton_lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._browser = None
                    cls._instance._pw = None
                    cls._instance._op_lock = threading.Lock()
        return cls._instance

    # ———————— 进程清理 ————————

    @classmethod
    def _ensure_atexit(cls):
        if not cls._atexit_registered:
            atexit.register(cls._atexit_cleanup)
            cls._atexit_registered = True

    @classmethod
    def _atexit_cleanup(cls):
        inst = cls._instance
        if inst is None:
            return
        browser = inst._browser
        if browser is not None:
            try:
                browser.browser.close()
            except Exception:
                pass
        if inst._pw is not None:
            try:
                inst._pw.stop()
            except Exception:
                pass
        inst._browser = None
        inst._pw = None

    # ———————— 核心操作 ————————

    def start(self) -> str:
        with self._op_lock:
            if self._browser and self._alive():
                logger.info("浏览器重用现有实例")
                return "✅ 浏览器已启动"

            self._force_cleanup()

            if not _PLAYWRIGHT_READY or PlaywrightBrowser is None:
                return "❌ 浏览器模块不可用（Playwright 未安装）"
            logger.info("创建新浏览器实例...")
            try:
                self._pw = sync_playwright().start()
                # 系统 Chrome（反检测指纹最真实；无 Chrome 时 launch 抛错转人话）
                browser = self._pw.chromium.launch(
                    channel="chrome",
                    headless=False,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--disable-extensions",
                        "--start-maximized",
                    ],
                )
            except Exception as e:
                logger.warning("浏览器启动失败: %s", e)
                try:
                    if self._pw:
                        self._pw.stop()
                except Exception:
                    pass
                self._pw = None
                return "❌ 浏览器启动失败：未检测到系统 Google Chrome，请先安装 Chrome 后重试"
            try:
                context = browser.new_context(
                    user_agent=get_random_ua(),
                    no_viewport=True,  # 视口跟随窗口（--start-maximized）
                    java_script_enabled=True,
                    locale="zh-CN",
                    timezone_id="Asia/Shanghai",
                    permissions=["geolocation"],
                )
                context.add_init_script(_INIT_SCRIPT)
                page = context.new_page()
                self._browser = PlaywrightBrowser(page, context, browser)
                self._ensure_atexit()
                logger.info("浏览器创建成功")
                return "✅ 新浏览器窗口已启动"
            except Exception as e:
                logger.warning("浏览器上下文创建失败: %s", e)
                try:
                    browser.close()
                    self._pw.stop()
                except Exception:
                    pass
                self._pw = None
                self._browser = None
                return f"❌ 浏览器启动失败：{type(e).__name__}"

    def stop(self) -> str:
        with self._op_lock:
            if self._browser:
                try:
                    logger.info("正在关闭浏览器...")
                    self._browser.browser.close()
                    logger.info("浏览器已关闭")
                except Exception as e:
                    logger.warning("关闭浏览器异常: %s", e)
                finally:
                    self._browser = None
            if self._pw:
                try:
                    self._pw.stop()
                except Exception:
                    pass
                self._pw = None
            return "✅ 浏览器已关闭"

    def _force_cleanup(self):
        """强制清理旧实例（包括残留的 Chrome 进程）"""
        if self._browser is not None:
            try:
                self._browser.browser.close()
            except Exception:
                pass
            self._browser = None
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None

    def _alive(self) -> bool:
        if not self._browser:
            return False
        try:
            if self._browser.page.is_closed():
                logger.info("页面已关闭，清理浏览器实例")
                self._force_cleanup()
                return False
            if not self._browser.browser.is_connected():
                logger.info("浏览器连接断开，清理实例")
                self._force_cleanup()
                return False
            return True
        except Exception as e:
            logger.warning("浏览器检测失效: %s", e)
            self._force_cleanup()
            return False

    def get_driver(self):
        if not self._browser:
            return None
        if not self._alive():
            return None
        return self._browser

    def set_browser(self, browser):
        """注入外部浏览器实例（自行管理生命周期的场景）"""
        with self._op_lock:
            self._browser = browser
            if browser:
                self._ensure_atexit()

    @property
    def running(self) -> bool:
        return self._browser is not None and self._alive()

    @property
    def current_url(self) -> str:
        if not self._browser or not self._alive():
            return ""
        try:
            return self._browser.page.url
        except Exception:
            return ""

    @property
    def current_title(self) -> str:
        if not self._browser or not self._alive():
            return ""
        try:
            return self._browser.page.title()
        except Exception:
            return ""

    def screenshot(self) -> bytes:
        """全页 PNG 截图（给人看的证据）"""
        with self._op_lock:
            if not self._browser:
                raise RuntimeError("浏览器未启动")
            if not self._alive():
                raise RuntimeError("浏览器已断开")
            return self._browser.page.screenshot(type="png")

    def screenshot_cdp(self, format: str = "jpeg", quality: int = 70) -> str:
        """视口截图直接返回 base64（jpeg 无需 PIL 转码，快 2-3 倍）"""
        with self._op_lock:
            if not self._browser:
                raise RuntimeError("浏览器未启动")
            if not self._alive():
                raise RuntimeError("浏览器已断开")
            data = self._browser.page.screenshot(
                type=format, quality=quality if format == "jpeg" else None)
            return base64.b64encode(data).decode()


browser_manager = BrowserManager()
