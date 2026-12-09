"""IP 地理位置（T52 2026-12-09）：ip2region 官方 Python binding（py-ip2region 3.x，
Apache-2.0）+ xdb 数据文件。数据文件不入库（data/ 运行时产物，11MB），缺失时自动
下载；全部失败降级返回 None——定位是增值展示，不阻塞主链路。

数据源（2026-12-09 实测）：GitHub raw 本机不通（000）、gitee 大文件需登录（raw 返回
55 字节 LFS 指针）、jsdelivr 可达（lionsoul2014/ip2region@master）——来源列表按此排序，
多源容错；下载原子写（tmp + rename），中途重启自愈。
"""
import os
import threading
import urllib.request

_SOURCES_V4 = [
    # jsdelivr 国内有 CDN 节点，2026-12-09 实测可达；fastly 兜底
    "https://cdn.jsdelivr.net/gh/lionsoul2014/ip2region@master/data/ip2region_v4.xdb",
    "https://fastly.jsdelivr.net/gh/lionsoul2014/ip2region@master/data/ip2region_v4.xdb",
]
_XDB_NAME = "ip2region_v4.xdb"

_lock = threading.Lock()
_searcher = None  # content-buffer 模式：整文件进内存（11MB），无文件句柄 → 线程安全
_state = None  # "ok" / None（未初始化或初始化失败）


def _data_dir() -> str:
    from utils.data_path import root_path
    return os.path.join(root_path(), "data")


def _ensure_xdb(db_path: str) -> bool:
    """本地无有效 xdb 时按来源列表下载（>1MB 才算有效，防错误页/指针被当成数据）。"""
    if os.path.isfile(db_path) and os.path.getsize(db_path) > 1024 * 1024:
        return True
    for url in _SOURCES_V4:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "XiaoYuanAI/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            if len(data) <= 1024 * 1024:
                continue  # 响应不是数据本体
            tmp = db_path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, db_path)
            return True
        except Exception:
            continue
    return False


def _init() -> None:
    global _searcher, _state
    try:
        from ip2region import searcher
        from ip2region import util as _util
        db_path = os.path.join(_data_dir(), _XDB_NAME)
        if not _ensure_xdb(db_path):
            _state = None
            return
        with open(db_path, "rb") as f:
            content = f.read()
        _searcher = searcher.new_with_buffer(_util.IPv4, content)
        _state = "ok"
    except Exception:
        _searcher = None
        _state = None


def _split_location(raw: str):
    """xdb 原始串 → 展示串「大概位置」。新旧两种格式兼容：
    新 v4 格式=国家|省|市|ISP|CN；旧格式=国家|0|省|市|ISP（区域段为 0）——
    只取省/市两段（ISP 等尾段不展示）；直辖市（北京/北京市）合并；保留段/空段跳过。
    例：中国|江苏省|南京市|南京新锋信息|CN → 江苏省·南京市；美国|0|0|0|0 → 美国；
    0/Reserved → None。"""
    parts = (raw or "").split("|")
    if not parts or parts[0] in ("", "0", "Reserved"):
        return None
    country = parts[0]
    old_fmt = len(parts) > 2 and parts[1] in ("", "0", "Reserved")
    prov = parts[2] if old_fmt and len(parts) > 2 else parts[1]
    city = parts[3] if old_fmt and len(parts) > 3 else (parts[2] if len(parts) > 2 else "")
    prov = prov if prov not in ("", "0", "Reserved") else ""
    city = city if city not in ("", "0", "Reserved") else ""
    if prov and city and (city == prov or city.startswith(prov) or prov.startswith(city)):
        loc = city or prov
    elif prov and city:
        loc = f"{prov}·{city}"
    else:
        loc = city or prov
    if loc:
        return loc if country == "中国" else f"{country}·{loc}"
    return country


def lookup(ip: str):
    """IP → 大概位置（省·市）字符串；查询失败/未初始化返回 None。线程安全。"""
    global _searcher, _state
    if _state != "ok":
        with _lock:
            if _state != "ok":
                _init()
    if _state != "ok" or _searcher is None:
        return None
    try:
        return _split_location(_searcher.search(ip))
    except Exception:
        return None
