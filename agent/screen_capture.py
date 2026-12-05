"""屏幕截图纯函数（T41 2026-12-05）：mss 全屏截图——自动化 LLM 工具与
WS 用户面共用同一实现（单事实源）。

两个消费方：
- agent/tools/monitor_tools.py 的 take_screenshot（自动化 LLM「截图监控」，
  返回字符串塞回对话给模型看）
- agent/ws_client.py 的 take_screenshot 用户面（Agent 页「屏幕监控」卡，
  管理员网页/手机回显本机屏幕，截图=给人看的证据）

mss 为纯 Python ctypes 实现（Windows API），exe 打包零二进制负担。
"""

import base64
import io
import threading

# WS 载荷护栏：等比缩放最大宽（网页/手机回显够清晰，截屏给人看非 AI 输入）
MAX_WIDTH = 1280

# mss 实例并发抓取互斥（截屏是瞬时独占操作，串行化防交错）
_lock = threading.Lock()


def list_monitors() -> list:
    """枚举显示器：[{index, width, height}]（index 0=全部合并）。失败抛异常。"""
    import mss
    with mss.mss() as sct:
        return [{"index": i, "width": m["width"], "height": m["height"]}
                for i, m in enumerate(sct.monitors)]


def capture_screen(monitor: int = 0, max_width: int = MAX_WIDTH):
    """截取屏幕，返回 (data_url, width, height, monitors)。

    monitor: 0=全部显示器合并，1/2/3=单个显示器（越界抛 ValueError）；
    max_width: 等比缩放最大宽（None 不缩放）。
    任何失败抛异常——调用方各自转人话（LLM 字符串 / WS ok=False detail）。"""
    import mss
    from PIL import Image

    with _lock:
        with mss.mss() as sct:
            monitors = [{"index": i, "width": m["width"], "height": m["height"]}
                        for i, m in enumerate(sct.monitors)]
            if monitor == 0:
                region = sct.monitors[0]
            elif 1 <= monitor < len(sct.monitors):
                region = sct.monitors[monitor]
            else:
                raise ValueError(f"无效显示器编号：可用 0-{len(sct.monitors) - 1}")
            raw = sct.grab(region)
            img = Image.frombytes("RGB", raw.size, raw.rgb)

    if max_width and img.width > max_width:
        img = img.resize((max_width, int(img.height * max_width / img.width)),
                         Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/jpeg;base64,{b64}", img.width, img.height, monitors


def capture_for_ws(monitor: int = 0) -> dict:
    """WS 用户面默认回调（ws_client 未注册 on_screenshot 时的内置实现）：
    返回 {ok, image, width, height, monitors, detail}，失败 ok=False + 人话。"""
    try:
        data_url, w, h, monitors = capture_screen(monitor)
        return {"ok": True, "image": data_url, "width": w, "height": h,
                "monitors": monitors, "detail": ""}
    except Exception as e:
        return {"ok": False, "detail": f"截图失败：{e}"}
