# -*- coding: utf-8 -*-
"""部署完成冒烟（T63-C5，2026-12-11 用户问「部署的新页面你能自动化测试吗」立项）
——交付工作流「测试关卡二」自动化脚本，部署后验收前跑，零 LLM 消耗（不发任何对话）。

与 test/e2e/test_prod_smoke.py（纯 HTTP 静态面：assets/health/llms.txt）互补，
本脚本专查「灰度分流 + 管理员体验」这条用户痛点链路：
  ① 首页/登录页正常渲染
  ② /version.json 版本号 + 验收 tag 可读（T63 起 tag 为验收批次判定依据）
  ③ 管理员登录拿到 xy_fe=next cookie（「部署了管理员还是老版」的回归锁，
     根因=邮箱登录漏设 cookie / 从不续期——本脚本只验密码通道，邮箱通道由
     test_release.py 单测锁）
  ④ 管理员视角 /version.json = 待验收版（与 /admin/release 的 next 一致且
     pending_review=True）；无 cookie 视角 = stable 旧版（灰度分流双端正确）
  ⑤ 后台「验收规范」「版本发布」两页渲染正常
  ⑥（可选）普通账号登录：无 xy_fe cookie 且仍看 stable

跑法（管理员账号经参数/环境变量传入，不写死）：
    venv\\Scripts\\python.exe scripts/deploy_smoke.py --url https://cjyuanai.cn \\
        --admin-user <管理员用户名> --admin-pass <密码>
    # 或环境变量 SMOKE_ADMIN_USER / SMOKE_ADMIN_PASS；普通账号 --user-user/--user-pass
出口码 0=全绿 / 1=有失败项（失败继续跑完其余项，末尾统一报清单）。
"""
import argparse
import json
import os
import sys

import requests

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FAILS = []
NOTES = []


def check(name: str, ok: bool, detail: str = ""):
    mark = "OK  " if ok else "FAIL"
    line = f"[{mark}] {name}" + (f" —— {detail}" if detail else "")
    print(line)
    if not ok:
        FAILS.append(name)
    else:
        NOTES.append(name)


def http_get(base: str, path: str, cookies=None, headers=None):
    return requests.get(f"{base}{path}", timeout=15, allow_redirects=True,
                        cookies=cookies, headers=headers)


def text_of(r) -> str:
    return r.content.decode("utf-8", errors="replace")


def fetch_version(base: str, cookies=None) -> dict:
    """version.json 可读性检查 + 返回内容（带 cookie = 分流视角）"""
    r = http_get(base, "/version.json", cookies=cookies)
    if r.status_code != 200:
        return {"_error": f"HTTP {r.status_code}"}
    try:
        return r.json()
    except Exception:
        return {"_error": f"非 JSON（content-type={r.headers.get('content-type')}）"}


def browser_checks(args, stable_version: dict):
    from playwright.sync_api import sync_playwright
    base = args.url.rstrip("/")

    with sync_playwright() as p:
        b = p.chromium.launch(channel=args.channel,
                              headless=bool(args.headless != 0))
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        pg = ctx.new_page()
        pg.set_default_timeout(30000)

        # ① 首页 + 登录页渲染
        try:
            pg.goto(f"{base}/", wait_until="domcontentloaded")
            ok = "小元AI" in (pg.title() or "")
            check("首页渲染（品牌标题）", ok, f"title={pg.title()!r}")
        except Exception as e:
            check("首页渲染（品牌标题）", False, str(e)[:120])
        try:
            pg.goto(f"{base}/login", wait_until="domcontentloaded")
            pg.wait_for_selector('input[placeholder="用户名"]', timeout=20000)
            check("登录页渲染（输入框就位）", True)
        except Exception as e:
            check("登录页渲染（输入框就位）", False, str(e)[:120])

        # ③ 管理员登录 → xy_fe cookie（回归锁核心）
        try:
            pg.fill('input[placeholder="用户名"]', args.admin_user)
            pg.fill('input[placeholder="密码"]', args.admin_pass)
            pg.evaluate("""() => {
              const labels = Array.from(document.querySelectorAll('label'));
              const agree = labels.find(l => l.textContent.includes('我已阅读并同意'));
              const cb = agree && agree.querySelector('input[type=checkbox]');
              if (cb && !cb.checked) cb.click();
            }""")
            pg.locator(".login-btn").click()
            pg.wait_for_selector("textarea", state="visible", timeout=30000)
            check("管理员登录成功（进入对话页）", True)
            cookies = {c["name"]: c["value"] for c in ctx.cookies()}
            check("管理员拿到 xy_fe=next 灰度 cookie",
                  cookies.get("xy_fe") == "next",
                  f"cookie={cookies.get('xy_fe', '（缺失）')}"
                  + ("（非生产域 cookie domain=.cjyuanai.cn 不生效属预期）"
                     if ".cjyuanai.cn" not in base else ""))
        except Exception as e:
            check("管理员登录成功并拿到 xy_fe=next 灰度 cookie", False, str(e)[:160])
            cookies = {}

        # ④ 双端分流：管理员 cookie 视角 = next（且=待验收版）；无 cookie = stable
        admin_version = fetch_version(base, cookies=cookies)
        check("管理员视角 /version.json 可读", "_error" not in admin_version,
              admin_version.get("_error", ""))
        if "_error" not in admin_version:
            check("管理员视角 version 有值", bool(admin_version.get("version")))
            check("管理员视角 tag 有值（验收批次绑定）", bool(admin_version.get("tag")),
                  f"tag={admin_version.get('tag') or '（缺失）'}")
            check("无 cookie 视角 = stable 旧版（普通用户分流正确）",
                  "_error" not in stable_version and
                  stable_version.get("version") != admin_version.get("version"),
                  f"stable={stable_version.get('version')} / admin={admin_version.get('version')}")

        # 与发布 API 对齐：pending_review 且 next=管理员所见版本
        try:
            token = pg.evaluate("localStorage.getItem('token') || ''")
            r = http_get(base, "/api/v1/admin/release",
                         headers={"Authorization": f"Bearer {token}"})
            rel = r.json() if r.status_code == 200 else {}
            check("发布 API：管理员看到的是待验收 next（pending_review=True）",
                  rel.get("pending_review") is True,
                  f"pending_review={rel.get('pending_review')} next={rel.get('next')}")
            check("发布 API：next 与管理员视角版本一致",
                  rel.get("next") == admin_version.get("version"),
                  f"api={rel.get('next')} / 页面={admin_version.get('version')}")
        except Exception as e:
            check("发布 API：管理员看到的是待验收 next（pending_review=True）", False, str(e)[:120])
            check("发布 API：next 与管理员视角版本一致", False, str(e)[:120])

        # ⑤ 后台两页渲染
        for path, expect_text in (("/chat/admin/acceptance", "部署验收规范"),
                                  ("/chat/admin/release", "待验收新版本")):
            try:
                pg.goto(f"{base}{path}", wait_until="domcontentloaded")
                pg.wait_for_selector(f"text={expect_text}", timeout=20000)
                check(f"后台「{path.rsplit('/', 1)[-1]}」页渲染", True)
            except Exception as e:
                check(f"后台「{path.rsplit('/', 1)[-1]}」页渲染", False, str(e)[:120])

        # ⑥ 普通账号（可选）：无 xy_fe cookie 且视角 = stable
        if args.user_user and args.user_pass:
            ctx2 = b.new_context(viewport={"width": 1280, "height": 900})
            pg2 = ctx2.new_page()
            pg2.set_default_timeout(30000)
            try:
                pg2.goto(f"{base}/login", wait_until="domcontentloaded")
                pg2.fill('input[placeholder="用户名"]', args.user_user)
                pg2.fill('input[placeholder="密码"]', args.user_pass)
                pg2.evaluate("""() => {
                  const labels = Array.from(document.querySelectorAll('label'));
                  const agree = labels.find(l => l.textContent.includes('我已阅读并同意'));
                  const cb = agree && agree.querySelector('input[type=checkbox]');
                  if (cb && !cb.checked) cb.click();
                }""")
                pg2.locator(".login-btn").click()
                pg2.wait_for_selector("textarea", state="visible", timeout=30000)
                ucookies = {c["name"]: c["value"] for c in ctx2.cookies()}
                check("普通账号登录无 xy_fe cookie", "xy_fe" not in ucookies,
                      f"xy_fe={ucookies.get('xy_fe', '（无，正确）')}")
                uver = fetch_version(base, cookies=ucookies)
                check("普通账号视角 = stable 旧版",
                      "_error" not in uver and uver.get("version") == stable_version.get("version"),
                      f"user={uver.get('version')} / stable={stable_version.get('version')}")
            except Exception as e:
                check("普通账号登录无 xy_fe cookie", False, str(e)[:160])
                check("普通账号视角 = stable 旧版", False, str(e)[:160])
            finally:
                ctx2.close()
        else:
            print("[SKIP] 普通账号分流校验（未提供 --user-user/--user-pass，"
                  "以「无 cookie=stable」项覆盖分流侧）")

        ctx.close()
        b.close()


def main():
    ap = argparse.ArgumentParser(description="部署完成冒烟（测试关卡二，零 LLM 消耗）")
    ap.add_argument("--url", required=True, help="生产地址，如 https://cjyuanai.cn")
    ap.add_argument("--admin-user", default=os.getenv("SMOKE_ADMIN_USER", ""),
                    help="管理员用户名（或环境变量 SMOKE_ADMIN_USER）")
    ap.add_argument("--admin-pass", default=os.getenv("SMOKE_ADMIN_PASS", ""),
                    help="管理员密码（或环境变量 SMOKE_ADMIN_PASS）")
    ap.add_argument("--user-user", default=os.getenv("SMOKE_USER_USER", ""),
                    help="普通测试账号用户名（可选）")
    ap.add_argument("--user-pass", default=os.getenv("SMOKE_USER_PASS", ""),
                    help="普通测试账号密码（可选）")
    ap.add_argument("--channel", default="msedge", help="Playwright 浏览器通道（默认 msedge 零下载）")
    ap.add_argument("--headless", type=int, default=1, help="1=无头（默认） 0=有头观察")
    args = ap.parse_args()
    if not args.admin_user or not args.admin_pass:
        ap.error("必须提供管理员账号：--admin-user/--admin-pass 或环境变量 SMOKE_ADMIN_USER/SMOKE_ADMIN_PASS")

    base = args.url.rstrip("/")
    print(f"== 部署冒烟开始：{base}（浏览器 {args.channel}，零 LLM 消耗） ==")
    if ".cjyuanai.cn" not in base:
        print("[提示] 非生产域：xy_fe cookie（domain=.cjyuanai.cn）浏览器拒收、"
              "无 next/stable 灰度目录——cookie/分流/version.json 相关项预期 FAIL，"
              "仅用于本地验证脚本链路健康；生产 cjyuanai.cn 上必须全绿。")

    # ② 纯 HTTP：首页 200 + version.json 合法（无 cookie=stable 视角）
    r = http_get(base, "/")
    check("首页 HTTP 200", r.status_code == 200, f"HTTP {r.status_code}")
    stable_version = fetch_version(base)
    check("stable /version.json 可读", "_error" not in stable_version,
          stable_version.get("_error", ""))
    if "_error" not in stable_version:
        check("stable version 有值", bool(stable_version.get("version")),
              f"version={stable_version.get('version')}")

    try:
        browser_checks(args, stable_version)
    except Exception as e:
        check("浏览器链路执行", False, f"{type(e).__name__}: {str(e)[:160]}")

    print()
    if FAILS:
        print(f"== 冒烟失败 {len(FAILS)}/{len(FAILS) + len(NOTES)} 项 ==")
        for f in FAILS:
            print(f"  ✗ {f}")
        sys.exit(1)
    print(f"== 冒烟全绿（{len(NOTES)} 项）——可进入管理员人工验收（测试关卡三） ==")
    sys.exit(0)


if __name__ == "__main__":
    main()
