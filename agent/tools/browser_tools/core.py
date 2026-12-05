"""浏览器生命周期工具（T42 C2 2026-12-05）

selenium_tools/core.py + browser_info_tools.py 同义迁移：对 Playwright 底座
（browser_manager 接口形状保留，工具零改动）。12 个工具 = 启动/关闭、网站
（预设编号/名称/自定义）、状态/URL、刷新、Cookie、截图。
"""
from langchain_core.tools import tool
from spiderlx.core.browser_manager import browser_manager
from agent.tools.errors import classify_error


@tool
def launch_new_browser() -> str:
    """
    启动浏览器实例，是所有网页操作的前置条件。
    如果浏览器已启动，则直接返回成功；否则创建新实例。
    """
    try:
        return browser_manager.start()
    except Exception as e:
        return classify_error(e, "启动浏览器失败")


@tool
def get_website_info() -> str:
    """获取当前配置的网站信息（如可用的网站列表及编号）"""
    driver = browser_manager.get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器"
    try:
        info = driver.website_info
        return f"✅ 网站信息：{info}"
    except Exception as e:
        return classify_error(e, "获取网站信息失败")


@tool
def open_website_by_code(code: int) -> str:
    """根据编号打开预设网站"""
    driver = browser_manager.get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器"
    try:
        name, target_url = driver.open_website(code=code)
        return f"✅ 已打开网站：{name} | {target_url}"
    except Exception as e:
        return classify_error(e, "打开网站失败")


@tool
def open_website_by_name(name: str) -> str:
    """根据名称打开预设网站"""
    driver = browser_manager.get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器"
    try:
        name, target_url = driver.open_website(name=name)
        return f"✅ 已打开网站：{name} | {target_url}"
    except Exception as e:
        return classify_error(e, "打开网站失败")


@tool
def open_custom_url(url: str) -> str:
    """打开任意自定义网址"""
    driver = browser_manager.get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器"
    # C10（2026-10-29）：浏览器自定义 URL 校验——此前无校验，内网/file:// 可达
    # （审计第 12 条），复用 safe_fetch 的 validate_url（私有网段/file 协议拒绝）
    try:
        from spiderlx.core.requests.safe_fetch import validate_url
        validate_url(url)
    except Exception as e:
        return f"❌ 网址校验未通过: {e}"
    try:
        name, target_url = driver.open_website(url=url)
        return f"✅ 已打开网址：{name} | {target_url}"
    except Exception as e:
        return classify_error(e, "打开网址失败")


@tool
def refresh_page() -> str:
    """刷新当前浏览器页面"""
    driver = browser_manager.get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器并打开网页"
    try:
        driver.refresh()
        return "✅ 页面已刷新"
    except Exception as e:
        return classify_error(e, "刷新失败")


@tool
def load_cookies() -> str:
    """加载本地保存的 Cookie 到当前浏览器页面"""
    driver = browser_manager.get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器并打开网站"
    try:
        have = driver.use_cookies()
        if have:
            return "✅ Cookie 已加载"
        return '⚠️ 没有找到可用的 Cookie 文件，未加载成功，需提示用户手动登录！'
    except Exception as e:
        return classify_error(e, "加载 Cookie 失败")


@tool
def save_cookies() -> str:
    """保存当前页面的 Cookie 到本地文件"""
    driver = browser_manager.get_driver()
    if not driver:
        return "❌ [致命] 请先调用 launch_new_browser 启动浏览器并打开网站"
    try:
        driver.get_cookies()
        return "✅ Cookie 已保存"
    except Exception as e:
        return classify_error(e, "保存 Cookie 失败")


@tool
def close_browser() -> str:
    """关闭浏览器窗口"""
    try:
        return browser_manager.stop()
    except Exception as e:
        return classify_error(e, "关闭浏览器失败")


@tool
def get_browser_status() -> str:
    """检查浏览器是否存活，返回运行状态和当前页面信息"""
    try:
        if not browser_manager.running:
            return "❌ 浏览器未启动"
        return f"✅ 浏览器运行中\nURL: {browser_manager.current_url}\n标题: {browser_manager.current_title}"
    except Exception as e:
        return classify_error(e, "获取状态失败")


@tool
def get_current_url() -> str:
    """获取浏览器当前页面的 URL"""
    try:
        url = browser_manager.current_url
        if not url:
            return "❌ 浏览器未启动或无页面"
        return f"当前 URL: {url}"
    except Exception as e:
        return classify_error(e, "获取 URL 失败")


@tool
def take_browser_screenshot() -> str:
    """
    截取浏览器当前页面的截图，返回 base64 图片数据。
    定位降级为「给人看的证据 / canvas 等无结构元素的视觉兜底」：
    结构感知与操作优先用 browser_snapshot + browser_click/type（ref 精确操作）。
    """
    try:
        import base64
        png = browser_manager.screenshot()
        b64 = base64.b64encode(png).decode()
        return f"截图成功，data:image/png;base64,{b64}"
    except RuntimeError as e:
        return f"❌ [致命] {e}"
    except Exception as e:
        return classify_error(e, "截图失败")
