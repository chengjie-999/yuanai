"""T52（2026-12-09）IP 大概位置：ip2region 解析与查询。纯解析测试零 IO；
真实 xdb 查询依赖本地 data/ip2region_v4.xdb（运行时产物，缺失自动跳过）。"""
import os
import pytest

from yuanai_core.pure.ip_region import _split_location, lookup


# ---- 纯解析（新旧两种 xdb 格式） ----
@pytest.mark.parametrize("raw,expect", [
    # 新 v4 格式：国家|省|市|ISP|CN
    ("中国|江苏省|南京市|南京新锋信息|CN", "江苏省·南京市"),
    ("中国|广东省|0|移动|CN", "广东省"),
    ("United States|California|Mountain View|Google LLC|US", "United States·California·Mountain View"),
    # 旧格式：国家|0|省|市|ISP
    ("中国|0|四川省|成都市|电信", "四川省·成都市"),
    ("中国|0|北京|北京市|电信", "北京市"),  # 直辖市合并
    ("美国|0|0|0|0", "美国"),
    # 无效
    ("", None),
    ("0|0|0|0|0|0", None),
    ("Reserved|Reserved|Reserved|0|0", None),
])
def test_split_location(raw, expect):
    assert _split_location(raw) == expect


def test_split_location_invalid_input():
    assert _split_location(None) is None


# ---- 真实查询（需本地 xdb，无则跳过） ----
_xdb = os.path.join(os.path.dirname(__file__), "..", "data", "ip2region_v4.xdb")


@pytest.mark.skipif(not os.path.isfile(_db := os.path.normpath(_xdb)),
                    reason="data/ip2region_v4.xdb 未下载（运行时自动拉取）")
class TestLookup:
    def test_domestic_ip(self):
        assert "南京" in (lookup("114.114.114.114") or "")

    def test_foreign_ip(self):
        assert "United States" in (lookup("8.8.8.8") or "")

    def test_loopback_none(self):
        assert lookup("127.0.0.1") is None

    def test_invalid_ip_none(self):
        assert lookup("not-an-ip") is None
