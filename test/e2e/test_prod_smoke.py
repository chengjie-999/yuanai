# -*- coding: utf-8 -*-
"""生产环境冒烟测试（2026-11-28 白屏教训立项）：部署后立刻可跑。

E2E 本地套件测的是 UI 行为，覆盖不到「跨容器文件系统」这类部署架构
问题（T28 白屏根因：stable 初始化落空 → /assets 全 404）。本套件纯 HTTP
零依赖（无浏览器/登录/LLM/写操作），抓部署后立刻可观察的故障面：
  ① 首页 200 + 品牌标题
  ② index.html 引用的全部 /assets/* 资源逐一 200（白屏根因类）
  ③ /version.json 合法 JSON（登录页版本号来源；404 回退 HTML = 版本永远「开发版」）
  ④ health / llms.txt / 智能体文档面 / PWA manifest / mascot

跑法（SMOKE_BASE 必填，未设置自动 skip，不误跑本地）：
    SMOKE_BASE=https://cjyuanai.cn pytest test/e2e/test_prod_smoke.py -v
部署后流程：推拉建完成 → 跑本套件 → 全绿才验收放量。
"""
import os
import re

import pytest

pytestmark = [pytest.mark.smoke]

BASE = os.getenv("SMOKE_BASE", "")
if not BASE:
    pytest.skip("SMOKE_BASE 未设置（如 SMOKE_BASE=https://cjyuanai.cn），跳过生产冒烟",
                allow_module_level=True)

import requests  # noqa: E402

ASSET_RE = re.compile(r'(?:src|href)="(/assets/[^"]+)"')


def _get(path: str) -> requests.Response:
    return requests.get(f"{BASE}{path}", timeout=15, allow_redirects=True)


def _text(r: requests.Response) -> str:
    """按 UTF-8 显式解码：nginx 响应头未带 charset，requests 回退
    ISO-8859-1 中文全乱码（2026-11-28 实测）——网页 meta 声明 UTF-8。"""
    return r.content.decode("utf-8", errors="replace")


def test_homepage_200_and_brand():
    r = _get("/")
    assert r.status_code == 200, f"首页 HTTP {r.status_code}"
    assert "小元AI" in _text(r), "首页缺失品牌标题"


def test_all_assets_load():
    """部署白屏根因类检查：index.html 引用的每个 /assets/* 必须 200——
    stable 空目录时全 404 即白屏（2026-11-28 事故就是这个）。"""
    r = _get("/")
    assert r.status_code == 200, f"首页 HTTP {r.status_code}"
    assets = sorted(set(ASSET_RE.findall(_text(r))))
    assert assets, "首页未引用任何 /assets 资源（异常）"
    missing = [a for a in assets if _get(a).status_code != 200]
    assert not missing, f"资源 404/异常（白屏风险）：{missing[:8]}"


def test_version_json_valid():
    """登录页版本号依赖 /version.json（T28）——文件缺失时 nginx 回退
    首页 HTML，json() 解析失败，登录页版本永远显示「开发版」。"""
    r = _get("/version.json")
    assert r.status_code == 200, f"version.json HTTP {r.status_code}"
    assert r.headers.get("content-type", "").startswith("application/json"), \
        f"version.json 返回非 JSON（content-type={r.headers.get('content-type')}）"
    data = r.json()
    assert data.get("version"), "version.json 缺 version 字段"


def test_health():
    assert _get("/health").json().get("status") == "healthy"


def test_llms_txt():
    r = _get("/llms.txt")
    assert r.status_code == 200 and r.text.strip()


def test_agent_docs_public():
    r = _get("/api/v1/agents/readme.md")
    assert r.status_code == 200 and _text(r).strip()


def test_pwa_manifest_and_mascot():
    assert _get("/manifest.webmanifest").status_code == 200
    assert _get("/mascot.svg").status_code == 200


if __name__ == "__main__":
    print("跑法：SMOKE_BASE=https://cjyuanai.cn pytest test/e2e/test_prod_smoke.py -v")
