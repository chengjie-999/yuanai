# -*- coding: utf-8 -*-
"""手机提醒——Server酱 微信推送（2026-12-08 用户拍板「任务完成后消息发手机」）。

AI 批次完工后调一条 HTTP，推送到用户微信（Server酱服务号）。
用法：
  python scripts/notify_phone.py "T48 账号切换完成" "改了存储层/切换器/E2E 绿"
  echo 详情 | python scripts/notify_phone.py "T48 完成" --stdin

配置：data/phone_notify.json → {"sendkey": "SCT..."}
（Server酱 sct.ftqq.com 微信扫码登录后首页即得 SendKey；data/ 已 gitignore 不入库）。
无配置/发送失败退出码非 0——提醒是锦上添花，失败不阻塞主流程。
"""
import argparse
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(REPO, "data", "phone_notify.json")
API = "https://sctapi.ftqq.com/{key}.send"
# Server酱限制：标题最长 32 字节、内容最长 32k（截断上限纪律：只取足够用的 4000）
TITLE_MAX = 32
DESP_MAX = 4000


def main():
    ap = argparse.ArgumentParser(description="手机提醒（Server酱 微信推送）")
    ap.add_argument("title", help="标题（≤32 字节）")
    ap.add_argument("content", nargs="*", default=[], help="内容（多段以换行拼接）")
    ap.add_argument("--stdin", action="store_true", help="内容从 stdin 读取（覆盖 content 参数）")
    args = ap.parse_args()

    key = None
    if os.path.exists(CFG):
        try:
            with open(CFG, "r", encoding="utf-8") as f:
                key = json.load(f).get("sendkey") or None
        except Exception:
            pass
    if not key:
        print("[notify_phone] 未配置 SendKey：sct.ftqq.com 微信扫码获取，写入 data/phone_notify.json")
        return 1

    content = "\n".join(args.content)
    if args.stdin:
        content = sys.stdin.read().strip()

    import requests
    try:
        r = requests.post(
            API.format(key=key),
            data={"title": args.title.encode("utf-8")[:TITLE_MAX].decode("utf-8", "ignore"),
                  "desp": content[:DESP_MAX]},
            timeout=10,
        )
        r.raise_for_status()
        body = r.json()
        if body.get("code") != 0:
            print(f"[notify_phone] 发送失败：{body.get('message') or body}")
            return 1
        print("[notify_phone] 已推送微信")
        return 0
    except Exception as e:
        print(f"[notify_phone] 发送异常：{e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
