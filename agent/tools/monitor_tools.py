from langchain_core.tools import tool


@tool
def take_screenshot(monitor: int = 0) -> str:
    """
    用 mss 截取屏幕，返回 base64 图片数据。
    参数 monitor: 显示器编号（0=所有显示器合并，1/2/3=单个显示器）
    """
    try:
        data_url, w, h, _monitors = capture_screen(monitor)
        return f"截图成功 {w}x{h}，{data_url}"
    except ValueError as e:
        return str(e)
    except Exception as e:
        return f"截图失败: {e}"


@tool
def list_monitors() -> str:
    """列出可用的显示器及尺寸"""
    try:
        lines = []
        for mon in list_monitors_raw():
            if mon["index"] == 0:
                lines.append(f"  0: 全部显示器合并 ({mon['width']}x{mon['height']})")
            else:
                lines.append(f"  {mon['index']}: 显示器{mon['index']} ({mon['width']}x{mon['height']})")
        return "可用显示器:\n" + "\n".join(lines)
    except Exception as e:
        return f"获取显示器失败: {e}"


def capture_screen(monitor: int = 0):
    """T41（2026-12-05）：实现收口 agent/screen_capture.py 单事实源
    （WS 用户面「屏幕监控」卡与 LLM 工具共用同一截图逻辑）"""
    from agent.screen_capture import capture_screen as _impl
    return _impl(monitor)


def list_monitors_raw() -> list:
    """T41（2026-12-05）：显示器枚举（同 screen_capture 单事实源）"""
    from agent.screen_capture import list_monitors as _impl
    return _impl()
