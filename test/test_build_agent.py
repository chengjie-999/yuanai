# -*- coding: utf-8 -*-
"""scripts/build_agent.py 纯函数测试——_fix_mojibake（v20261128 备注乱码教训，
2026-12-11 用户指出：Windows bash → Python argv 中文 GBK 字节被 latin-1 误读）"""
import importlib.util
import os
import sys

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "build_agent",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "scripts", "build_agent.py"))
build_agent = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(build_agent)
_fix_mojibake = build_agent._fix_mojibake


class TestFixMojibake:
    def test_正常中文原样返回(self):
        s = "T61-T65 同批：云边连接 v2 + 聊天气泡双端优化"
        assert _fix_mojibake(s) == s

    def test_mojibake_修复(self):
        # 「修复：」GBK 字节 D0DE B8B4 A3BA 被 latin-1 读成 ÐÞ¸´£º
        assert _fix_mojibake("ÐÞ¸´£º") == "修复："

    def test_mojibake_完整备注(self):
        mojibake = ("ÐÞ¸´£ºexe È± SSL Ö¤ÊéÎÄ¼þÖÂ¹¤×÷Ä£Ê½ÁÄÌì "
                    "FileNotFoundError£¨certifi cacert.pem ´ò°ü£©")
        expect = ("修复：exe 缺 SSL 证书文件致工作模式聊天 "
                  "FileNotFoundError（certifi cacert.pem 打包）")
        assert _fix_mojibake(mojibake) == expect

    def test_ascii_原样返回(self):
        assert _fix_mojibake("perf fixes") == "perf fixes"

    def test_空串与None安全(self):
        assert _fix_mojibake("") == ""
        assert _fix_mojibake(None) is None

    def test_含emoji或特殊字符不误伤(self):
        s = "修复 ✅ 上传 v20261211"
        assert _fix_mojibake(s) == s

    def test_版本号_ascii_不受影响(self):
        assert _fix_mojibake("20261211") == "20261211"


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
