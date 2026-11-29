# -*- coding: utf-8 -*-
"""分享页真浏览器渲染验证（2026-11-29）：mermaid 块沙箱 iframe 内 CDN 加载渲染
出 SVG；html 块沙箱 iframe 直渲。临时产物分享自动清理。"""
import sys

import requests
from playwright.sync_api import sync_playwright

BASE = "http://localhost:8000/api/v1"


def main():
    s = requests.Session()
    r = s.post(f"{BASE}/auth/login", json={"username": "__share_user__", "password": "test1234"})
    token = r.json().get("token") or r.json().get("access_token")
    h = {"Authorization": f"Bearer {token}"}
    r = s.post(f"{BASE}/chat/session/new", headers=h, json={"title": "浏览器渲染冒烟"})
    sid = r.json()["session_id"]
    content = (
        "```html\n<h1 style=\"color:teal\">你好图表</h1>\n```\n\n"
        "```mermaid\ngraph TD\n  A[开始] --> B[结束]\n```")
    r = s.post(f"{BASE}/chat/save", headers=h, json={
        "session_id": sid,
        "messages": [{"msg_id": "msg-browser-b1", "role": "assistant",
                      "content": content, "sender": "orchestrator"}],
    })
    assert r.status_code == 200, r.text[:200]
    r = s.post(f"{BASE}/chat/share/message/{sid}/msg-browser-b1", headers=h)
    url = f"http://localhost:8000{r.json()['url']}"
    # 错误路径：非法 mermaid 单独分享，应显示错误文字而非白块
    r = s.post(f"{BASE}/chat/save", headers=h, json={
        "session_id": sid,
        "messages": [{"msg_id": "msg-browser-bad", "role": "assistant",
                      "content": "```mermaid\n这不是合法图表\n```", "sender": "orchestrator"}],
    })
    r = s.post(f"{BASE}/chat/share/message/{sid}/msg-browser-bad", headers=h)
    url_bad = f"http://localhost:8000{r.json()['url']}"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge")  # 系统 Edge 零下载（E2E 同口径）
            page = browser.new_page()
            page.goto(url, wait_until="load", timeout=30000)
            # html 块：iframe 内 h1 渲染
            hf = page.frame_locator("iframe.hblock")
            hf.locator("h1").wait_for(timeout=10000)
            print("PASS html 块 iframe 直渲:", hf.locator("h1").inner_text())
            # mermaid 块：CDN 加载 + 渲染出 svg（最长等 20s，双 CDN 容错）
            mf = page.frame_locator("iframe.mmd")
            try:
                mf.locator("#mm1 svg").first.wait_for(timeout=20000)
                svg_txt = mf.locator("#mm1").inner_text()
                assert "开始" in svg_txt and "结束" in svg_txt, f"svg 缺图节点文字: {svg_txt[:120]}"
                print("PASS mermaid 渲染出 SVG 且含图节点:", svg_txt.replace(chr(10), " ")[:60])
            except Exception as e:
                err = mf.locator(".mm-err").first.inner_text() if mf.locator(".mm-err").count() else "无错误提示"
                print("FAIL mermaid 渲染:", err, "|", str(e)[:120])
                page.screenshot(path="mermaid_fail.png", full_page=True)
                browser.close()
                sys.exit(1)
            # 错误路径：非法图 → .mm-err 错误文字可见
            page2 = browser.new_page()
            page2.goto(url_bad, wait_until="load", timeout=30000)
            mf2 = page2.frame_locator("iframe.mmd")
            try:
                mf2.locator(".mm-err").first.wait_for(timeout=20000)
                print("PASS 非法图显示错误文字:", mf2.locator(".mm-err").first.inner_text()[:40])
            except Exception:
                print("FAIL 非法图无错误提示")
                page2.screenshot(path="mermaid_bad.png", full_page=True)
                browser.close()
                sys.exit(1)
            page.screenshot(path="share_page.png", full_page=True)
            browser.close()
        print("PASS 全页截图: share_page.png")
        print("SMOKE BROWSER GREEN:", url)
    finally:
        s.delete(f"{BASE}/chat/share/message/{sid}/msg-browser-b1", headers=h)
        s.delete(f"{BASE}/chat/share/message/{sid}/msg-browser-bad", headers=h)
        s.delete(f"{BASE}/chat/session/{sid}", headers=h)


if __name__ == "__main__":
    main()
