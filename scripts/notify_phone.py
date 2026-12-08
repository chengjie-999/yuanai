# -*- coding: utf-8 -*-
"""手机提醒——Server酱 微信推送（2026-12-08 用户拍板「任务完成后消息发手机」；
2026-12-08 二次反馈「消息结构整理一下，现在收到的就是一坨挤在一起的文字」→ 结构化推送）。

用法（结构化，每个位置参数=一行）：
  python scripts/notify_phone.py "T51 完工" "本次交付：" "-- CodeMirror 6 换芯" "-- 双链补全+图片粘贴" "验证：" "-- tsc/build 绿" "用户动作：" "-- 自测后自己推"
  echo 详情 | python scripts/notify_phone.py "T51 完工" --stdin

结构约定（自动渲染，无需手写标记）：
  - 以 "-- " 开头的行 → 无序列表项
  - 以中文/英文冒号结尾的短行（≤20 字）→ 小节标题
  - 其余行 → 正文段落；小节之间自动空行
Turbo 版 SendKey（sctp 开头）：desp 按 Markdown 渲染（## 标题 + - 列表）；
普通版（sct 开头）：降级为「【标题】」+「· 列表」纯文本，微信同样分行显示。

配置：data/phone_notify.json → {"sendkey": "SCT..."}
（Server酱 sct.ftqq.com 微信扫码登录后首页即得 SendKey；data/ 已 gitignore 不入库）。
无配置/发送失败退出码非 0——提醒是锦上添花，失败不阻塞主流程。
"""
import argparse
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(REPO, "data", "phone_notify.json")
API = "https://sctapi.ftqq.com/{key}.send"
# Server酱限制：标题最长 32 字节、内容最长 32k（截断上限纪律：只取足够用的 4000）
TITLE_MAX = 32
DESP_MAX = 4000

HEADING_RE = re.compile(r"^[^：:]{1,20}[：:]$")


def render_lines(lines, turbo):
    """结构化行 → 微信正文。turbo=True 走 Markdown，否则纯文本降级。"""
    out = []
    for line in lines:
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("-- "):
            out.append(f"- {line[3:]}" if turbo else f"· {line[3:]}")
        elif HEADING_RE.match(line):
            out.append(f"## {line[:-1]}" if turbo else f"【{line[:-1]}】")
        else:
            out.append(line)
    return "\n\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="手机提醒（Server酱 微信推送）")
    ap.add_argument("title", help="标题（≤32 字节）")
    ap.add_argument("content", nargs="*", default=[], help="内容行（每参数一行；-- 开头=列表项；冒号结尾短行=小节标题）")
    ap.add_argument("--stdin", action="store_true", help="内容从 stdin 读取（覆盖 content 参数，按行解析）")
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

    lines = args.content
    if args.stdin:
        lines = [ln.rstrip() for ln in sys.stdin.read().strip().splitlines()]

    turbo = key.startswith("sctp")
    content = render_lines(lines, turbo)
    if not content:
        print("[notify_phone] 内容为空，跳过推送")
        return 1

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
