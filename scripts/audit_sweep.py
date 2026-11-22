# -*- coding: utf-8 -*-
"""四维扫描防回流（T23-P2，2026-11-22）——把 2026-11-22 四维扫描报告
（重复冗余/架构/安全合规/高危 bug）已修类别的检查沉淀为可执行脚本，
pre-commit 每次提交自动跑：新代码重犯同类问题当场拦截。

检查类别（与 T23 P0/P1/P2 修复一一对应）：
  A. 越权面：PUT/POST 端点改全局配置无 require_admin（P0-① 类）
  B. 用量/归属伪造：/agent 端点取 body.user_id 而非设备绑定（P0-② 类）
  C. 前端直渲注入：dangerouslySetInnerHTML 无 sanitize（P0-③ 类）
  D. 时区：LLM 可见链路 datetime.now()（P1-⑤ 类）
  E. Agent urllib 自建请求（P2-③ 类——统一走 agent_remote）
  F. 余额口径：绕过 db.get_user_balance 自算 paid-billed（P2-④ 类）

口径：白名单豁免（既有存量已登记），只拦新增；误报可改 _ALLOW 表。
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

# 扫描范围
PY_DIRS = ["api", "yuanai_core", "agent", "db", "utils", "config"]
FE_DIRS = ["frontend/src"]

# ---- A. 越权面：写配置端点缺 require_admin ----
_A_ALLOW = {
    # (file, line) 已审查豁免（存量或非全局配置端点）
}
_A_RE = re.compile(
    r"(@router\.(put|post|delete)\([^\n]*\n(?:.|\n){0,30}?def (\w+))"
)


def _check_a(problems):
    for d in PY_DIRS:
        for dp, _dirs, files in os.walk(d):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(dp, fn).replace("\\", "/")
                src = io.open(path, encoding="utf-8").read()
                for m in re.finditer(r"@router\.(put|post|delete)\(\"([^\"]+)\"\)\s*\nasync def (\w+)", src):
                    method, route, fname = m.groups()
                    # 只查「函数体内写 models.json 配置」的端点（改全局配置面）
                    body = src[m.end():m.end() + 1500]
                    if "_write_models_file" not in body and "write_models_file" not in body:
                        continue
                    if "require_admin" not in body:
                        line = src[:m.start()].count("\n") + 1
                        if (path, line) in _A_ALLOW:
                            continue
                        problems.append(f"A 越权面: {path}:{line} {method.upper()} {route} "
                                        f"写 models.json 配置但无 require_admin")


# ---- B. /agent 端点取 body.user_id ----
_B_ALLOW = {
    # bridge-memory：C2 已审计——只认 CLAUDE_BRIDGE_AGENT_ID 桥接专用设备，
    # body.user_id 是桥接服务写入指定用户记忆的合法语义（非用户伪造面）
    "api/v1/agent/router.py:782",
}


def _check_b(problems):
    for d in ("api/v1/agent",):
        for dp, _dirs, files in os.walk(d):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(dp, fn).replace("\\", "/")
                src = io.open(path, encoding="utf-8").read()
                for m in re.finditer(r'@router\.(post|get)\(\"([^\"]+)\"\)[\s\S]{0,200}?def (\w+)', src):
                    method, route, fname = m.groups()
                    body = src[m.end():m.end() + 800]
                    if re.search(r'r\.get\("user_id"\)|body\.user_id', body) \
                            and "resolve_agent_uid" not in body \
                            and "require_agent_uid" not in body:
                        line = src[:m.start()].count("\n") + 1
                        if (f"{path}:{line}") in _B_ALLOW:
                            continue
                        problems.append(f"B 用量伪造: {path}:{line} {route} 取请求体 user_id "
                                        f"而非设备绑定（resolve_agent_uid/require_agent_uid）")


# ---- C. 前端直渲注入无 sanitize ----
_C_ALLOW = {
    # svgSanitize.ts 自身 + HtmlViewer iframe（srcDoc 沙箱，非直渲 DOM）
    "frontend/src/components/chat/svgSanitize.ts",
    "frontend/src/components/chat/HtmlViewer.tsx",
    # admin 代码监控页：直渲内容来自本机监控产物（管理员可控数据面），
    # 且页面本身 admin-only（存量登记，防回流只管用户面新增）
    "frontend/src/components/admin/MonitorTab.tsx",
}
_C_SANITIZED = ("sanitizeSvg(", "buildInlineHtmlSrcDoc")


def _check_c(problems):
    for dp, _dirs, files in os.walk("frontend/src"):
        if dp == "frontend/src/components/chat":
            pass
        for fn in files:
            if not fn.endswith((".tsx", ".ts")):
                continue
            path = os.path.join(dp, fn).replace("\\", "/")
            if path in _C_ALLOW:
                continue
            src = io.open(path, encoding="utf-8").read()
            for m in re.finditer(r"dangerouslySetInnerHTML=\{\{ __html: ([^}]+) \}\}", src):
                arg = m.group(1)
                if not any(s in arg for s in _C_SANITIZED):
                    line = src[:m.start()].count("\n") + 1
                    problems.append(f"C 直渲注入: {path}:{line} dangerouslySetInnerHTML "
                                    f"未走 sanitize（svg→sanitizeSvg / html→buildInlineHtmlSrcDoc）")


# ---- D. LLM 可见链路 datetime.now() ----
_D_ALLOW = {
    "api/v1/ratelimit.py",       # 限流窗口判定（非 LLM 可见时间）
    "api/v1/chat/router.py",     # 既有先例（审计已核）
    "db/session.py",             # 既有大量（时区修复按点推进，见 P1 纪要）
    "yuanai_core/pure/beijing_time.py",
    "utils/sensitive_data.py",
    # 文件名时间戳（非 LLM 可见展示）
    "yuanai_core/tools/data_tools.py",
    # 护栏节流/看门狗相对时间（UTC 一致口径，非展示）
    "api/v1/chat/candidate_worker.py",
    "api/v1/chat/memory_organize.py",
    "api/v1/agent/plan_sync.py",
    "api/v1/plan/store.py",
}
_D_FILES = ("yuanai_core/tools/", "yuanai_core/pure/", "agent/orchestrator.py",
            "api/v1/chat/", "api/v1/agent/", "api/v1/planet/", "api/v1/plan/")


def _check_d(problems):
    for base in _D_FILES:
        if not os.path.isdir(base):
            continue
        for dp, _dirs, files in os.walk(base):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(dp, fn)
                if path in _D_ALLOW:
                    continue
                src = io.open(path, encoding="utf-8").read()
                if "beijing_time" in src:
                    continue
                for m in re.finditer(r"(?<!beijing_)datetime\.now\(\)", src):
                    line = src[:m.start()].count("\n") + 1
                    problems.append(f"D 时区: {path}:{line} LLM 可见链路 datetime.now() "
                                    f"——用 yuanai_core.pure.beijing_time.beijing_now()")


# ---- E. Agent 自建 urllib（统一 agent_remote） ----
# 范围=agent/ 目录（Agent→云端桥接语义）；yuanai_core 的外部 API 调用
# （搜索/NCBI/天气）不是桥接面，不在收口范围
_E_ALLOW = {
    "agent/main.py",                # register_device 公开端点（异常分类语义，豁免）
    "agent/datanalysis/scripts/",
    "agent/tray.py",                # exe 更新/下载（文件下载场景，需流式进度）
    "agent/terminal.py",            # 下载类请求（同上）
    "agent/verify_plan.py",         # 验证脚本故意裸 urllib（独立客户端视角验证服务端）
    "agent/verify_vault_sync.py",   # 同上
}


def _check_e(problems):
    for dp, _dirs, files in os.walk("agent"):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dp, fn).replace("\\", "/")
            if any(path.startswith(a) for a in _E_ALLOW):
                continue
            src = io.open(path, encoding="utf-8").read()
            for m in re.finditer(r"urllib\.request\.(urlopen|Request)", src):
                line = src[:m.start()].count("\n") + 1
                problems.append(f"E urllib 自建: {path}:{line} ——统一走 "
                                f"yuanai_core/pure/agent_remote.py 单点")


# ---- F. 余额口径绕过 ----
_F_ALLOW = {
    # admin 用户管理页展示收款明细（不参与余额判定）；/auth/cost 的 paid 展示
    "api/v1/admin/users.py",
    "api/v1/auth/router.py",
    "api/v1/admin/resources.py",    # 成本分析（后台口径）
    "api/v1/admin/analytics.py",
}


def _check_f(problems):
    for dp, _dirs, files in os.walk("api"):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dp, fn).replace("\\", "/")
            if path in _F_ALLOW:
                continue
            src = io.open(path, encoding="utf-8").read()
            for m in re.finditer(r"user_paid_totals\(\[?(\w+)", src):
                line = src[:m.start()].count("\n") + 1
                problems.append(f"F 余额口径: {path}:{line} 自算收款 ——余额单点 "
                                f"db.get_user_balance（事务内用 _money_in_session）")


def main() -> int:
    problems = []
    _check_a(problems)
    _check_b(problems)
    _check_c(problems)
    _check_d(problems)
    _check_e(problems)
    _check_f(problems)
    if problems:
        print("四维扫描防回流发现 %d 处（A越权/B伪造/C注入/D时区/E urllib/F余额）：" % len(problems))
        for p in problems:
            print("  " + p)
        print("确属误报时在 scripts/audit_sweep.py 的 _*_ALLOW 表登记豁免（带理由）。")
        return 1
    print("四维扫描防回流：全部通过（A-F 无新增）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
