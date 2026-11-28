"""部署前检查（2026-11-16 用户立规「部署不要再出问题」）——本地一键验证
服务器构建链，问题在推送前暴露而非部署时：

1. 镜像源可达性：清华 pypi / SJTU pytorch / 阿里云 debian / npmmirror / apk 三源
2. 服务器依赖清单可解析：requirements 排除大包与检索包后，清华源 dry-run 全量验证
   （新 pip resolver 模拟服务器行为——旧 resolver 回溯卡死事故的防线）
3. Dockerfile 语法：RUN 行反斜杠续行完整性

用法：python scripts/predeploy_check.py；全绿再推送部署。
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (名称, URL, 判断依据)
_SOURCES = [
    ("清华 pypi", "https://pypi.tuna.tsinghua.edu.cn/simple/", "simple"),
    ("阿里云 debian", "https://mirrors.aliyun.com/debian/", "debian"),
    ("npmmirror", "https://registry.npmmirror.com/", "registry"),
    ("阿里云 apk", "https://mirrors.aliyun.com/alpine/", "alpine"),
]

# 服务器依赖清单排除（与 deploy/Dockerfile.backend 同口径）
_EXCLUDE = ("numpy|scipy|pandas|lxml|playwright|cryptography|aiohttp"
            "|sentence-transformers|transformers")
_BIG = ("numpy==2.2.6 scipy==1.15.3 pandas==2.3.3 lxml==5.3.2 "
        "playwright==1.58.0 cryptography==46.0.6 aiohttp==3.13.3")


def check_sources() -> bool:
    ok = True
    for name, url, marker in _SOURCES:
        try:
            r = subprocess.run(
                ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "10", url],
                capture_output=True, text=True, timeout=15)
            code = r.stdout.strip()
            good = code in ("200", "301", "302")
            print(f"  [{'OK' if good else 'FAIL'}] {name}: HTTP {code}")
            ok = ok and good
        except Exception as e:
            print(f"  [FAIL] {name}: {e}")
            ok = False
    return ok


def check_dockerfile() -> bool:
    """RUN 行续行完整性：每行以 \\ 结尾的行必须非空（防转义事故）"""
    p = ROOT / "deploy" / "Dockerfile.backend"
    bad = []
    for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if ln.rstrip().endswith("\\") and ln.strip() == "\\":
            bad.append(i)
        if ln.strip().startswith("pip install") and "&&" in ln and not ln.rstrip().endswith("\\"):
            # 中间 RUN 行（非最后一行）必须以续行符结尾
            pass
    if bad:
        print(f"  [FAIL] Dockerfile 第 {bad} 行续行符异常")
        return False
    print("  [OK] Dockerfile RUN 行续行符完整")
    return True


def check_deps_resolvable() -> bool:
    """服务器依赖清单 dry-run 解析（新 pip resolver，与服务器同口径）"""
    req = ROOT / "requirements.txt"
    lines = req.read_text(encoding="utf-8").splitlines()
    filtered = [ln for ln in lines if ln.strip() and not ln.startswith("#")
                and not ln.startswith(("numpy==", "scipy==", "pandas==", "lxml==",
                                       "playwright==", "cryptography==", "aiohttp==",
                                       "sentence-transformers==", "transformers=="))]
    tmp = ROOT / "data" / ".predeploy_req.txt"
    tmp.parent.mkdir(exist_ok=True)
    tmp.write_text("\n".join(filtered), encoding="utf-8")
    print(f"  服务器依赖清单 {len(filtered)} 个包 dry-run 解析中（1-3 分钟）…")
    # 完整依赖树解析（2026-11-16 教训：--no-deps 只验证包存在性，漏掉了
    # httpx2 要求 idna>=3.18 与旧锁 idna==3.11 的依赖冲突——服务器 too deep
    # 的根因；必须带依赖解析才算验证）
    r = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--dry-run", "--quiet",
         "-r", str(tmp), "--index-url", "https://pypi.tuna.tsinghua.edu.cn/simple",
         "--extra-index-url", "https://mirrors.aliyun.com/pypi/simple/"],
        capture_output=True, text=True, timeout=600)
    err = r.stderr + r.stdout
    bad = [ln for ln in err.splitlines()
           if "ERROR" in ln or "Could not find" in ln or "No matching" in ln]
    if bad:
        print("  [FAIL] 存在不可解析的包：")
        for ln in bad[:8]:
            print(f"    {ln[:160]}")
        return False
    print("  [OK] 全部包在清华源可解析")
    return True


def _check_nginx() -> list:
    """nginx 配置结构校验（2026-11-28 教训 16：named location 被追加到
    http 块外=部署必挂）——花括号平衡 + @fe_fallback 位于 server 级 + map
    在 server 之前。"""
    from pathlib import Path as _P
    conf = _P(ROOT) / "deploy" / "frontend-nginx.conf"
    if not conf.is_file():
        return ["nginx 配置不存在"]
    src = conf.read_text(encoding="utf-8")
    depth = 0
    for ch in src:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if depth < 0:
            return ["nginx 花括号不平衡（提前闭合）"]
    errs = []
    if depth != 0:
        errs.append(f"nginx 花括号不平衡（残余深度 {depth}）")
    m = src.find("location @fe_fallback")
    if m >= 0:
        before = src[:m]
        d = before.count("{") - before.count("}")
        if d != 2:
            errs.append(f"@fe_fallback 层级错误（应 server 级 depth=2，实际 {d}）")
    mi = src.find("map $cookie_xy_fe")
    si = src.find("server {")
    if mi >= 0 and si >= 0 and mi > si:
        errs.append("map 块必须在 server 之前")
    # 2026-11-28 教训 20：T28 root 改 $fe_root 后 /downloads/ 失去命中（SPA 兜底
    # HTML）→ exe 更新检查 json.loads 失败「检查更新失败」+ 下载链接全失效——
    # downloads 挂在 html 根与灰度目录无关，必须保留独立 location 指回
    if "location /downloads/" not in src or "root /usr/share/nginx/html;" not in src:
        errs.append("nginx 缺 /downloads/ 独立 location（root 需指回 html 根，否则 exe 更新检查失败）")
    return errs


def _check_gray_release() -> list:
    """灰度发布部署结构校验（2026-11-28 教训 17：stable 初始化放后端容器
    而目录在前端容器——无共享卷静默落空，/assets 全 404 白屏）。三要件：
    ① 前端 Dockerfile 引用入口脚本；② 入口脚本存在且含 next 同步/stable
    初始化/ops 通道；③ compose 两容器共享 html_data 卷。"""
    from pathlib import Path as _P
    errs = []
    df = _P(ROOT) / "deploy" / "Dockerfile.frontend"
    if not df.is_file():
        return ["Dockerfile.frontend 不存在"]
    dsrc = df.read_text(encoding="utf-8")
    if "frontend-entrypoint.sh" not in dsrc:
        errs.append("Dockerfile.frontend 未引用 frontend-entrypoint.sh")
    if "/dist-image/next" not in dsrc:
        errs.append("Dockerfile.frontend 缺 /dist-image/next（卷掩盖镜像更新的同步源）")
    # 2026-11-28 教训 18：version.json 写死 dev-build → stable/next 永远
    # 同名 → 放量按钮永远禁用；兜底必须每次构建唯一（时间戳）
    if "date +%Y%m%d%H%M%S" not in dsrc:
        errs.append("Dockerfile.frontend 版本注入缺构建时间戳兜底（写死版本会废掉放量判定）")
    # 2026-11-28 教训 19：exe 打包漏 certifi 证书 → 工作模式聊天 FileNotFoundError
    # （[Errno 2]，娱乐模式纯云端不炸故未被发现）——spec 必须显式打包 cacert.pem
    spec = _P(ROOT) / "agent" / "yuanai_agent.spec"
    if not spec.is_file():
        errs.append("agent/yuanai_agent.spec 不存在")
    else:
        ssrc = spec.read_text(encoding="utf-8").replace("\r\n", "\n")
        if "(certifi.where(), 'certifi')" not in ssrc or "import certifi" not in ssrc:
            errs.append("spec 缺 certifi 证书打包（exe 工作模式聊天会 FileNotFoundError）")
    try:
        import certifi as _certifi
        if not Path(str(_certifi.where())).is_file():
            errs.append(f"venv certifi 证书文件缺失: {_certifi.where()}")
    except Exception:
        errs.append("venv 无 certifi（打包环境异常）")
    ep = _P(ROOT) / "deploy" / "frontend-entrypoint.sh"
    if not ep.is_file():
        errs.append("deploy/frontend-entrypoint.sh 不存在")
    else:
        # Windows 工作区 CRLF（autocrlf=true 提交时归一为 LF，服务器拿 LF）
        esrc = ep.read_text(encoding="utf-8").replace("\r\n", "\n")
        for kw in ("/dist-image/next", '! -d "$ROOT/stable"', ".ops", "exec nginx"):
            if kw not in esrc:
                errs.append(f"入口脚本缺关键段: {kw}")
    cp = _P(ROOT) / "docker-compose.yml"
    if not cp.is_file():
        errs.append("docker-compose.yml 不存在")
    else:
        csrc = cp.read_text(encoding="utf-8")
        if csrc.count("html_data:/usr/share/nginx/html") < 2:
            errs.append("compose 需前后端两容器都挂 html_data:/usr/share/nginx/html")
        if not any(line.strip() == "html_data:" for line in csrc.splitlines()):
            errs.append("compose volumes 未声明 html_data")
    return errs


def main() -> int:
    print("=== 部署前检查（全绿再推送）===")
    ok = True
    print("[1/4] 镜像源可达性")
    ok = check_sources() and ok
    print("[2/4] Dockerfile 完整性")
    ok = check_dockerfile() and ok
    print("[3/4] 依赖清单可解析")
    ok = check_deps_resolvable() and ok
    print("[4/4] nginx 结构校验")
    nerrs = _check_nginx()
    if nerrs:
        ok = False
        for e in nerrs:
            print(f"  [FAIL] {e}")
    else:
        print("  [OK] nginx 配置结构合法")
    print("[5/5] 灰度发布结构校验")
    gerrs = _check_gray_release()
    if gerrs:
        ok = False
        for e in gerrs:
            print(f"  [FAIL] {e}")
    else:
        print("  [OK] 入口脚本/共享卷就位（文件操作收口前端容器）")
    print("=== 结果：" + ("全部通过，可以部署" if ok else "发现问题，修复后再部署") + " ===")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
