# -*- coding: utf-8 -*-
"""修复 downloads/versions.json 历史版本备注 mojibake（一次性数据清洗）。

背景（2026-12-11 用户指出 v20261128 备注乱码）：Windows bash → Python argv
中文 mojibake（GBK 字节被按 latin-1 读），曾整条乱码入库。根因已在
scripts/build_agent.py 的 _fix_mojibake 修复（上传入口清洗）；本脚本修
**已入库**的历史数据。

用法（服务器部署后跑一次）：
    docker compose exec backend python scripts/fix_version_notes.py --apply
    不加 --apply 仅预览对照。

versions.json 每次请求都读文件（api/v1/admin/agent_devices.py _load_versions），
改完即生效，无需重启。
"""
import argparse
import importlib.util
import json
import os
import sys

# Windows 控制台 GBK 打印 mojibake 字符会炸（UnicodeEncodeError）——统一 UTF-8
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.data_path import root_path  # noqa: E402

# scripts 非包——按文件路径加载 build_agent 取 _fix_mojibake（模块级仅常量+函数定义，安全）
_spec = importlib.util.spec_from_file_location(
    "build_agent", os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_agent.py"))
_build_agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_build_agent)
_fix_mojibake = _build_agent._fix_mojibake


def main() -> int:
    ap = argparse.ArgumentParser(description="修复 versions.json 备注 mojibake")
    ap.add_argument("--apply", action="store_true", help="不加仅预览")
    ap.add_argument("--path", default="", help="指定 versions.json 路径（默认 root_path()/downloads/versions.json，测试用）")
    args = ap.parse_args()

    path = args.path or os.path.join(root_path(), "downloads", "versions.json")
    if not os.path.isfile(path):
        print(f"未找到 {path}")
        return 1
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    changed = 0
    for v in data.get("versions", []):
        note = v.get("note") or ""
        fixed = _fix_mojibake(note)
        if fixed != note:
            print(f"{v.get('version')}:\n  旧: {note[:80]}\n  新: {fixed[:80]}")
            changed += 1
            if args.apply:
                v["note"] = fixed

    if not changed:
        print("无 mojibake 备注，全部正常。")
        return 0
    if args.apply:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"已修复 {changed} 条并写回 {path}")
    else:
        print(f"共 {changed} 条待修复——确认无误后加 --apply 执行。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
