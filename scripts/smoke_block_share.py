# -*- coding: utf-8 -*-
"""代码块分享冒烟（本地真实链路，2026-11-29）：html 块沙箱渲染 + 代码块只分享代码"""
import json
import sys

import requests

BASE = "http://localhost:8000/api/v1"


def main():
    s = requests.Session()
    # 登录（注册接口有每 IP 每日限额——测试账号已存在走登录）
    r = s.post(f"{BASE}/auth/login", json={"username": "__share_user__", "password": "test1234"})
    if r.status_code != 200:
        r = s.post(f"{BASE}/auth/register", json={
            "username": "__share_user__", "password": "test1234",
            "agreement_accepted": True,
        })
        if r.status_code != 200:
            print("FAIL 登录/注册:", r.status_code, r.text[:200])
            sys.exit(1)
    token = r.json().get("token") or r.json().get("access_token")
    h = {"Authorization": f"Bearer {token}"}

    # 建会话 + 落消息：html 块（围栏序号 0）+ python 代码块（序号 1）
    r = s.post(f"{BASE}/chat/session/new", headers=h, json={"title": "块分享冒烟"})
    assert r.status_code == 200, f"会话创建 {r.status_code} {r.text[:200]}"
    sid = r.json()["session_id"]
    content = ("这是演示\n\n```html\n<div style=\"color:red\">你好图表</div>\n```\n\n"
               "第一步\n```python\nprint('block-one')\n```\n\n"
               "第二步\n```python\nprint('block-two')\n```")
    r = s.post(f"{BASE}/chat/save", headers=h, json={
        "session_id": sid,
        "messages": [{"msg_id": "msg-smoke-b1", "role": "assistant",
                      "content": content, "sender": "orchestrator"}],
    })
    assert r.status_code == 200, f"落库 {r.status_code} {r.text[:200]}"

    # 1) 整条消息分享：html 块沙箱 iframe 直渲 + python 代码块 codehead
    r = s.post(f"{BASE}/chat/share/message/{sid}/msg-smoke-b1", headers=h)
    assert r.status_code == 200, f"消息分享 {r.status_code} {r.text[:200]}"
    url = r.json()["url"]
    page = s.get(f"http://localhost:8000{url}").text
    checks = [
        ('class="hblock" sandbox="allow-scripts"' in page, "html 块沙箱 iframe"),
        ("你好图表" in page, "html 块内容内嵌"),
        ("print(&#x27;block-one&#x27;)" in page, "代码块 codehead 渲染"),
        ("AI 生成" in page and "举报入口" in page, "C5+C7 标识"),
    ]
    for ok, name in checks:
        print(("PASS" if ok else "FAIL"), "消息分享:", name)
        if not ok:
            sys.exit(1)

    # 2) 代码块分享：围栏序号 = html(0) / python block-one(1) / python block-two(2)
    for idx, expect, absent in [
        (1, "block-one", ("block-two", "你好图表")),
        (2, "block-two", ("block-one", "你好图表")),
    ]:
        r = s.post(f"{BASE}/chat/share/message/{sid}/msg-smoke-b1/block/{idx}", headers=h)
        assert r.status_code == 200, f"代码块分享 {r.status_code} {r.text[:200]}"
        curl = r.json()["url"]
        page = s.get(f"http://localhost:8000{curl}").text
        checks = [
            ("代码分享" in page, f"index={idx} 短标题「代码分享」"),
            (expect in page, f"index={idx} 只含目标代码块"),
            (all(a not in page for a in absent), f"index={idx} 不含其他块/正文"),
            ("codehead" in page and "python" in page, f"index={idx} 语言标签头"),
            ("AI 生成" in page and "举报入口" in page, f"index={idx} C5+C7 标识"),
        ]
        for ok, name in checks:
            print(("PASS" if ok else "FAIL"), "代码块分享:", name)
            if not ok:
                sys.exit(1)
        # 撤销 → 404
        s.delete(f"{BASE}/chat/share/message/{sid}/msg-smoke-b1/block/{idx}", headers=h)
        assert s.get(f"http://localhost:8000{curl}").status_code == 404
        print("PASS", f"index={idx} 撤销下线")

    s.delete(f"{BASE}/chat/share/message/{sid}/msg-smoke-b1", headers=h)
    s.delete(f"{BASE}/chat/session/{sid}", headers=h)
    print("SMOKE ALL GREEN:", url)


if __name__ == "__main__":
    main()
