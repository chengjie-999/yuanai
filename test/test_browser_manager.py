"""T42 C4（2026-12-05）browser_manager（Playwright 底座）生命周期测试

零浏览器零网络——sync_playwright 打桩返回假链（launch/new_context/add_init_
script/new_page），PlaywrightBrowser 注入假 page。覆盖：启动成功/重用/launch
失败转人话、上下文失败清理、停止、健康检查、get_driver 断开、截图锁定。
"""
import pytest

from spiderlx.core import browser_manager as bm


class _FakePage:
    def __init__(self, closed=False, connected=True):
        self._closed = closed
        self._connected = connected
        self.url = "https://example.com/"
        self._shots = []

    def is_closed(self):
        return self._closed

    def title(self):
        return "示例页"

    def screenshot(self, **kw):
        self._shots.append(kw)
        return b"PNGDATA"

    def locator(self, sel):
        raise NotImplementedError


class _FakeBrowser:
    def __init__(self, page, context_fail=False):
        self._page = page
        self._context_fail = context_fail
        self.closed = False
        self._connected = True
        self.context_kwargs = None

    def is_connected(self):
        return self._connected and not self.closed

    def close(self):
        self.closed = True

    def new_context(self, **kwargs):
        self.context_kwargs = kwargs
        if self._context_fail:
            raise RuntimeError("boom")
        return _FakeContext(self._page)


class _FakeContext:
    def __init__(self, page):
        self._page = page
        self.init_scripts = []

    def add_init_script(self, script):
        self.init_scripts.append(script)

    def new_page(self):
        return self._page


class _FakeLaunch:
    def __init__(self, page=None, fail=False, context_fail=False):
        self._page = page or _FakePage()
        self._fail = fail
        self._context_fail = context_fail
        self.launch_kwargs = None

    def launch(self, **kwargs):
        self.launch_kwargs = kwargs
        if self._fail:
            raise RuntimeError("Executable doesn't exist at ...chrome.exe")
        return _FakeBrowser(self._page, context_fail=self._context_fail)


class _FakePW:
    def __init__(self, fail=False, context_fail=False, page=None):
        self._fail = fail
        self._context_fail = context_fail
        self.started = 0
        self.stopped = 0
        self.launch_calls = []
        # 普通属性（非 property）：多次访问必须是同一实例，manager 记录 launch_kwargs
        self.chromium = _FakeLaunch(page=page or _FakePage(), fail=fail, context_fail=context_fail)

    def start(self):
        self.started += 1
        return self

    def stop(self):
        self.stopped += 1


@pytest.fixture(autouse=True)
def _reset_singleton():
    """测试间重置单例，避免状态串扰"""
    bm.BrowserManager._instance = None
    yield
    bm.BrowserManager._instance = None


@pytest.fixture
def fake_pw(monkeypatch):
    """打桩 sync_playwright + PlaywrightBrowser（纯假链，manager 本体逻辑照跑）"""
    holder = {}

    def _patch(fake_pw_instance, fake_browser_cls):
        holder["pw"] = fake_pw_instance
        holder["browser_cls"] = fake_browser_cls
        monkeypatch.setattr(bm, "sync_playwright", lambda: fake_pw_instance)
        monkeypatch.setattr(bm, "PlaywrightBrowser", fake_browser_cls)

    _patch.holder = holder
    return _patch


def test_start_creates_new_browser(fake_pw):
    page = _FakePage()
    pw = _FakePW(page=page)
    captured = {}

    class _PB:
        def __init__(self, p, ctx, b):
            captured["page"], captured["ctx"], captured["b"] = p, ctx, b
            self.page, self.context, self.browser = p, ctx, b
            self.website_info = {}

    fake_pw(pw, _PB)
    out = bm.BrowserManager().start()
    assert out == "✅ 新浏览器窗口已启动"
    assert captured["page"] is page
    # 系统 Chrome + 反自动化参数
    assert pw.chromium.launch_kwargs["channel"] == "chrome"
    assert pw.chromium.launch_kwargs["headless"] is False
    assert "--disable-blink-features=AutomationControlled" in pw.chromium.launch_kwargs["args"]
    assert bm.BrowserManager().running


def test_start_reuses_existing(fake_pw):
    pw = _FakePW()

    class _PB:
        def __init__(self, p, ctx, b):
            self.page, self.context, self.browser = p, ctx, b
            self.website_info = {}

    fake_pw(pw, _PB)
    mgr = bm.BrowserManager()
    assert mgr.start() == "✅ 新浏览器窗口已启动"
    assert mgr.start() == "✅ 浏览器已启动"
    assert pw.started == 1  # 第二次不重建


def test_start_launch_failure_human_message(fake_pw):
    fake_pw(_FakePW(fail=True), type("PB", (), {"__init__": lambda *a: None}))
    out = bm.BrowserManager().start()
    assert "未检测到系统 Google Chrome" in out and "安装 Chrome" in out
    assert not bm.BrowserManager().running


def test_start_context_failure_cleans_up(fake_pw):
    """new_context 抛错 → 关 browser/stop pw → 返回失败人话"""
    pw = _FakePW(context_fail=True)
    fake_pw(pw, type("PB", (), {"__init__": lambda *a: None}))
    out = bm.BrowserManager().start()
    assert "浏览器启动失败" in out
    assert pw.stopped == 1


def test_stop_closes(fake_pw):
    pw = _FakePW()

    class _PB:
        def __init__(self, p, ctx, b):
            self.page, self.context, self.browser = p, ctx, b
            self.website_info = {}

    fake_pw(pw, _PB)
    mgr = bm.BrowserManager()
    mgr.start()
    out = mgr.stop()
    assert out == "✅ 浏览器已关闭"
    assert not mgr.running
    assert pw.stopped == 1


def test_get_driver_none_when_disconnected(fake_pw):
    pw = _FakePW()

    class _PB:
        def __init__(self, p, ctx, b):
            self.page, self.context, self.browser = p, ctx, b
            self.website_info = {}

    fake_pw(pw, _PB)
    mgr = bm.BrowserManager()
    mgr.start()
    # 页面被关 → 健康检查失败 → get_driver 返回 None（并清理）
    mgr._browser.page._closed = True
    assert mgr.get_driver() is None
    assert mgr._browser is None


def test_alive_false_when_browser_disconnected(fake_pw):
    pw = _FakePW()

    class _PB:
        def __init__(self, p, ctx, b):
            self.page, self.context, self.browser = p, ctx, b
            self.website_info = {}

    fake_pw(pw, _PB)
    mgr = bm.BrowserManager()
    mgr.start()
    mgr._browser.browser._connected = False
    assert not mgr.running
    assert mgr._browser is None  # 健康检查失败即强制清理


def test_current_url_title_properties(fake_pw):
    pw = _FakePW()

    class _PB:
        def __init__(self, p, ctx, b):
            self.page, self.context, self.browser = p, ctx, b
            self.website_info = {}

    fake_pw(pw, _PB)
    mgr = bm.BrowserManager()
    assert mgr.current_url == ""  # 未启动 → 空串
    mgr.start()
    assert mgr.current_url == "https://example.com/"
    assert mgr.current_title == "示例页"


def test_screenshot_requires_running(fake_pw):
    mgr = bm.BrowserManager()
    with pytest.raises(RuntimeError):
        mgr.screenshot()


def test_screenshot_cdp_returns_base64(fake_pw):
    import base64
    pw = _FakePW()

    class _PB:
        def __init__(self, p, ctx, b):
            self.page, self.context, self.browser = p, ctx, b
            self.website_info = {}

    fake_pw(pw, _PB)
    mgr = bm.BrowserManager()
    mgr.start()
    b64 = mgr.screenshot_cdp(format="jpeg", quality=70)
    assert base64.b64decode(b64) == b"PNGDATA"
    assert mgr._browser.page._shots[-1] == {"type": "jpeg", "quality": 70}
