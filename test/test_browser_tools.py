"""T42 C4（2026-12-05）browser_tools 结构化感知三件套 + 异常分类测试

零浏览器零网络——browser_manager.get_driver 打桩返回假 driver（page 各方法
mock）。覆盖：snapshot 树+ref 表合成与截断、ref 格式校验防注入、click/type
失效人话、type 的 fill 回退、wait_for 参数校验、classify_error 分类。
"""
import pytest
from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError

from agent.tools.browser_tools import core, perception
from agent.tools.errors import classify_error


class _FakeLocator:
    def __init__(self, count=1, click_ok=True, fill_ok=True, value=""):
        self._count = count
        self._click_ok = click_ok
        self._fill_ok = fill_ok
        self._value = value
        self.first = self
        self.clicked = 0
        self.filled = []
        self.pressed = []
        self.waited = []

    def count(self):
        return self._count

    def click(self, timeout=None):
        self.clicked += 1
        if not self._click_ok:
            raise PlaywrightError("element is not enabled")
        return None

    def fill(self, text, timeout=None):
        if not self._fill_ok:
            raise PlaywrightError("Element is not an <input>, <textarea> or [contenteditable] element")
        self.filled.append(text)
        self._value = text

    def press_sequentially(self, text, timeout=None):
        self.pressed.append(text)
        self._value = text

    def wait_for(self, state="visible", timeout=None):
        self.waited.append(state)


class _FakePage:
    def __init__(self, tree="", refs=None, locator=None):
        self.url = "https://example.com/"
        self._title = "示例页"
        self._tree = tree
        self._refs = refs or []
        self._locator = locator or _FakeLocator()
        self.evaluate_calls = []

    def title(self):
        return self._title

    def locator(self, sel):
        if sel.startswith("[__pwref"):
            return self._locator
        return self  # body 等：aria_snapshot 挂在 page 本身上

    def aria_snapshot(self, timeout=None):
        return self._tree

    def evaluate(self, js, arg):
        self.evaluate_calls.append((js, arg))
        return self._refs

    def get_by_text(self, text):
        return self._locator


class _FakeDriver:
    def __init__(self, page=None):
        self.page = page or _FakePage()


@pytest.fixture(autouse=True)
def _fake_manager(monkeypatch):
    """打桩 browser_manager.get_driver / running / current_url / current_title / screenshot"""
    holder = {}

    def _get_driver():
        return holder.get("driver")

    monkeypatch.setattr(core.browser_manager, "get_driver", _get_driver)
    monkeypatch.setattr(perception.browser_manager, "get_driver", _get_driver)
    return holder


# ———————— browser_snapshot ————————

def test_snapshot_requires_browser(_fake_manager):
    out = perception.browser_snapshot.invoke({})
    assert "请先调用 launch_new_browser" in out


def test_snapshot_tree_and_refs(_fake_manager):
    page = _FakePage(tree="- button \"确定\"\n- textbox \"搜索框\"", refs=[
        {"ref": "e1", "role": "button", "name": "确定", "tag": "button"},
        {"ref": "e2", "role": "textbox", "name": "搜索框", "tag": "input"},
    ])
    _fake_manager["driver"] = _FakeDriver(page)
    out = perception.browser_snapshot.invoke({})
    assert "https://example.com/" in out
    assert "确定" in out
    assert "[e1] button '确定'" in out
    assert "[e2] textbox '搜索框'" in out
    # 注入 JS 的选择器与参数透传
    assert page.evaluate_calls and page.evaluate_calls[0][1] == perception._INTERACTIVE_SELECTOR


def test_snapshot_empty_refs_hint(_fake_manager):
    _fake_manager["driver"] = _FakeDriver(_FakePage(tree="", refs=[]))
    out = perception.browser_snapshot.invoke({})
    assert "无" in out


def test_snapshot_tree_truncated(_fake_manager):
    big = "- button \"x\"\n" * 3000  # 超过 4000 字符
    _fake_manager["driver"] = _FakeDriver(_FakePage(tree=big, refs=[]))
    out = perception.browser_snapshot.invoke({})
    assert "已截断" in out
    assert len(out) < len(big) + 500


# ———————— browser_click ————————

def test_click_ok(_fake_manager):
    loc = _FakeLocator(count=1)
    _fake_manager["driver"] = _FakeDriver(_FakePage(locator=loc))
    out = perception.browser_click.invoke({"ref": "e3"})
    assert "已点击 [e3]" in out
    assert loc.clicked == 1


def test_click_stale_ref(_fake_manager):
    _fake_manager["driver"] = _FakeDriver(_FakePage(locator=_FakeLocator(count=0)))
    out = perception.browser_click.invoke({"ref": "e9"})
    assert "可重试" in out and "browser_snapshot" in out


@pytest.mark.parametrize("bad", ["e1\" x=\"y", "x5", "e", "", "e0x"])
def test_click_rejects_bad_ref(_fake_manager, bad):
    # 注：None 等非字符串在 langchain 层 pydantic schema 即拦截，无需函数内兜底
    _fake_manager["driver"] = _FakeDriver()
    out = perception.browser_click.invoke({"ref": bad})
    assert "参数错误" in out


def test_click_requires_browser(_fake_manager):
    out = perception.browser_click.invoke({"ref": "e1"})
    assert "请先调用 launch_new_browser" in out


# ———————— browser_type ————————

def test_type_fill_ok(_fake_manager):
    loc = _FakeLocator(count=1)
    _fake_manager["driver"] = _FakeDriver(_FakePage(locator=loc))
    out = perception.browser_type.invoke({"ref": "e2", "text": "你好"})
    assert "已输入 [e2]" in out
    assert loc.filled == ["你好"]


def test_type_fallback_sequential(_fake_manager):
    """fill 抛错（contenteditable 等）→ 点击聚焦后逐键输入"""
    loc = _FakeLocator(count=1, fill_ok=False)
    _fake_manager["driver"] = _FakeDriver(_FakePage(locator=loc))
    out = perception.browser_type.invoke({"ref": "e2", "text": "abc"})
    assert "已输入 [e2]" in out
    assert loc.clicked == 1 and loc.pressed == ["abc"]


def test_type_stale_ref(_fake_manager):
    _fake_manager["driver"] = _FakeDriver(_FakePage(locator=_FakeLocator(count=0)))
    out = perception.browser_type.invoke({"ref": "e9", "text": "x"})
    assert "可重试" in out and "browser_snapshot" in out


# ———————— browser_wait_for ————————

def test_wait_for_visible(_fake_manager):
    loc = _FakeLocator()
    _fake_manager["driver"] = _FakeDriver(_FakePage(locator=loc))
    out = perception.browser_wait_for.invoke({"text": "加载完成"})
    assert "已出现" in out
    assert loc.waited == ["visible"]


def test_wait_for_hidden(_fake_manager):
    loc = _FakeLocator()
    _fake_manager["driver"] = _FakeDriver(_FakePage(locator=loc))
    out = perception.browser_wait_for.invoke({"text": "遮罩", "state": "hidden"})
    assert "已消失" in out
    assert loc.waited == ["hidden"]


def test_wait_for_bad_state(_fake_manager):
    _fake_manager["driver"] = _FakeDriver()
    out = perception.browser_wait_for.invoke({"text": "x", "state": "gone"})
    assert "参数错误" in out


# ———————— 截图兜底 + 异常分类 ————————

def test_screenshot_degrades(_fake_manager, monkeypatch):
    """take_browser_screenshot 定位=人看证据；RuntimeError 转致命"""
    class _M:
        running = True
        current_url = "https://example.com/"
        current_title = "x"

        def screenshot(self):
            raise RuntimeError("浏览器未启动")

    monkeypatch.setattr(core, "browser_manager", _M())
    out = core.take_browser_screenshot.invoke({})
    assert "致命" in out and "浏览器未启动" in out


def test_classify_error_tags():
    assert "[可重试]" in classify_error(PlaywrightTimeoutError("page.click: Timeout 30000ms exceeded"))
    assert "[可重试]" in classify_error(PlaywrightError("<div> intercepts pointer events"))
    assert "[致命]" in classify_error(PlaywrightError("Target closed"))
    assert "[致命]" in classify_error(PlaywrightError("Browser has been closed"))
    assert "[致命]" in classify_error(PlaywrightError("protocol error"))
    assert "[致命]" in classify_error(PlaywrightError("navigation failed"))
    assert "[参数错误]" in classify_error(ValueError("无效网站编号"))
    assert "❌" == classify_error(RuntimeError("boom"))[:1]  # 未知 → 通用标签
