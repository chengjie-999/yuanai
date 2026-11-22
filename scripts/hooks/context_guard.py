# -*- coding: utf-8 -*-
"""上下文治理 hooks（2026-11-22，调研结论「主动压而非自动压 + 压缩丢细节根治」）：

- PreCompact：压缩前把完整会话 transcript 存档到 data/session-archive/
  （jsonl 全量留档，压缩丢细节后仍可回溯——gitignore，不进仓库）
- SessionStart(source=compact)：压缩完成后注入交接单
  plans/current-session.md（若存在非空）——每次提交时维护三行交接
  （改了什么/为何/下一步），压缩后模型无缝接续

输出契约：stdout 只输出 JSON（systemMessage / hookSpecificOutput.additionalContext），
失败静默 exit 0——治理钩子绝不能卡死会话（与 claude_guard 同一纪律）。
"""

import json
import os
import shutil
import sys
import time


def _root(data: dict) -> str:
    return str(data.get("cwd") or os.getcwd())


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return  # 无 stdin/坏 JSON：静默放行

    event = str(data.get("hook_event_name") or "")
    root = _root(data)

    if event == "PreCompact":
        tp = str(data.get("transcript_path") or "")
        archived = ""
        if tp and os.path.isfile(tp):
            try:
                dest_dir = os.path.join(root, "data", "session-archive")
                os.makedirs(dest_dir, exist_ok=True)
                sid = str(data.get("session_id") or "s")[:8]
                dest = os.path.join(
                    dest_dir,
                    "%s-%s.jsonl" % (time.strftime("%Y%m%d-%H%M%S"), sid))
                shutil.copyfile(tp, dest)
                archived = os.path.basename(dest)
            except Exception:
                pass
        msg = ("压缩前会话已存档：%s" % archived) if archived else "会话存档失败（跳过）"
        print(json.dumps({"systemMessage": msg}, ensure_ascii=False))

    elif event == "SessionStart":
        if str(data.get("source") or "") == "compact":
            handoff = os.path.join(root, "plans", "current-session.md")
            try:
                if os.path.isfile(handoff):
                    with open(handoff, "r", encoding="utf-8") as f:
                        text = f.read().strip()
                    if text:
                        print(json.dumps({
                            "hookSpecificOutput": {
                                "hookEventName": "SessionStart",
                                "additionalContext":
                                    "（压缩后交接单，接续当前任务）\n" + text,
                            }}, ensure_ascii=False))
            except Exception:
                pass


if __name__ == "__main__":
    main()
