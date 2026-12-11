"""本地 Agent 命令行入口

用法:
    python agent/main.py --server-url wss://cjyuanai.cn --agent-id 1

开发期以命令行脚本方式运行，前台输出日志，Ctrl+C 退出。
"""

import argparse
import asyncio
import json
import logging
import re
import signal
import socket
import sys
import os
import threading
import urllib.request

# 确保项目根目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.job_poller import AgentJobClient  # T61-C2：作业队列客户端（新默认）
from agent.pairing import pair_device  # T61-C3：设备码配对（首启/解绑后重新配对）
from agent.orchestrator import Orchestrator
from utils.data_path import root_path

logger = logging.getLogger("agent")

IDENTITY_FILE = os.path.join(root_path(), "data", "agent_identity.json")


def parse_args():
    p = argparse.ArgumentParser(description="小元AI 本地 Agent")
    p.add_argument("--server-url", default=None, help="云端 WebSocket 地址（默认 wss://cjyuanai.cn）")
    p.add_argument("--agent-id", default=None, help="Agent 唯一标识（机器模式：由安装注册自动获得）")
    p.add_argument("--agent-name", default="小元AI Agent", help="Agent 显示名称")
    p.add_argument("--agent-token", default=None, help="Agent 认证凭据（JWT 或注册获得的 agent_secret；默认：身份文件 > AGENT_TOKEN 环境变量）")
    p.add_argument("--install", metavar="安装码", default=None, help="首次安装：用后台签发的安装码注册本机（如 YUAN-XXXX-XXXX-XXXX）")
    p.add_argument("--tray", action="store_true", help="以托盘模式运行（默认命令行模式）")
    p.add_argument("--vault-sync", action="store_true",
                   help="命令行模式启动 vault 同步循环（托盘模式自动随配置启用）")
    p.add_argument("--no-plan-executor", action="store_true",
                   help="关闭计划执行器（默认开启：手机定计划、本机拉取执行）")
    return p.parse_args()


def load_identity() -> dict:
    """读取本机安装注册后保存的身份文件"""
    try:
        with open(IDENTITY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# T2 免输码自动注册（2026-11-06）：下载文件名内嵌预绑定安装码
# yuanai-agent-v{版本}_{安装码}.exe → 首启从自身文件名解析 → 静默注册；
# 文件名被改/码失效 → 输码弹窗兜底
_EXE_CODE_RE = re.compile(r"yuanai-agent-v[\w.\-]+_([A-Z0-9][A-Z0-9\-]{5,63})\.exe$", re.IGNORECASE)
_EXE_SETUP_CODE_RE = re.compile(r"yuanai-agent-setup-v[\w.\-]+_([A-Z0-9][A-Z0-9\-]{5,63})\.exe$", re.IGNORECASE)
# install_code.txt 里的码：YUAN-XXXX-XXXX-XXXX（完整校验，防坏文件注入）
_INSTALL_CODE_RE = re.compile(r"^YUAN-[A-Z0-9][A-Z0-9\-]{5,63}$")

# 安装码文件（2026-11-07 企业级安装器/引导程序写入）：exe 冻结模式 = 数据根
# %LOCALAPPDATA%\XiaoYuanAI\install_code.txt（安装器/bootstraper 同地写）；
# 源码模式 = 项目根（本地联调）
def _install_code_file() -> str:
    if getattr(sys, "frozen", False):
        from utils.data_path import frozen_data_root
        return os.path.join(frozen_data_root(), "install_code.txt")
    return os.path.join(root_path(), "install_code.txt")


def install_code_from_exe_name() -> str:
    """从自身 exe 文件名解析安装码（sys.executable 与 argv[0] 双查——快捷方式
    启动时 argv[0] 可能已改名，安装目录里的真实 exe 名才是下载原名）；
    兼容裸 exe 与 setup 安装器两种文件名"""
    for candidate in (getattr(sys, "executable", ""), sys.argv[0] if sys.argv else ""):
        base = os.path.basename(candidate or "")
        for pat in (_EXE_CODE_RE, _EXE_SETUP_CODE_RE):
            m = pat.search(base)
            if m:
                return m.group(1).upper()
    return ""


def install_code_from_file() -> str:
    """读安装码文件（免输码链路第二步，2026-11-07）：Inno 安装器 / bootstrap
    在安装时把码写进数据根 install_code.txt——安装后 exe 名固定为
    「小元AI Agent.exe」（不含码），首启读文件静默注册；读不到返回空"""
    try:
        with open(_install_code_file(), "r", encoding="utf-8") as f:
            code = (f.read() or "").strip().upper()
        if _INSTALL_CODE_RE.fullmatch(code):
            return code
    except Exception:
        pass
    return ""


def clear_install_code_file() -> None:
    """注册成功后清理码文件（码一次消费；防旧码干扰重装/换码）"""
    try:
        p = _install_code_file()
        if os.path.isfile(p):
            os.remove(p)
    except Exception:
        pass


def save_identity(identity: dict) -> dict:
    """保存身份文件（注册/配对共用）；exe 冻结模式与源码模式同路径
    （data_path 纪律 #5：一切数据写 root_path 的 data 目录）"""
    os.makedirs(os.path.dirname(IDENTITY_FILE), exist_ok=True)
    with open(IDENTITY_FILE, "w", encoding="utf-8") as f:
        json.dump(identity, f, ensure_ascii=False, indent=2)
    return identity


def register_device(server_url: str, install_code: str) -> dict:
    """设备注册核心（do_install 与托盘静默注册共用）：消费安装码 → 保存身份。
    失败抛异常（调用方决定 exit / 兜底弹窗）。"""
    # server-url 是 ws(s):// 形式（Agent 连接用），HTTP 调用需转 http(s)://
    http_base = server_url.replace("wss://", "https://").replace("ws://", "http://")
    payload = json.dumps({"install_code": install_code,
                          "machine_name": socket.gethostname()}).encode("utf-8")
    req = urllib.request.Request(
        f"{http_base}/api/v1/agent/register",
        data=payload, headers={"Content-Type": "application/json"}, method="POST",
    )
    resp = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))

    return save_identity({
        "server_url": server_url,
        "agent_id": resp["agent_id"],
        "agent_secret": resp["agent_secret"],
        "machine_name": resp.get("machine_name", socket.gethostname()),
    })


def do_install(server_url: str, install_code: str):
    """安装注册（CLI 语义）：消费安装码 → 云端注册设备 → 保存身份文件。
    失败打印原因并 exit（托盘模式请用 register_device + 兜底弹窗）。"""
    try:
        identity = register_device(server_url, install_code)
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8")).get("detail", str(e))
        except Exception:
            detail = str(e)
        print(f"安装失败: {detail}")
        sys.exit(1)
    except Exception as e:
        print(f"安装失败（网络或服务异常）: {e}")
        sys.exit(1)

    print("=" * 50)
    print(f"安装成功！本机已注册为 Agent #{identity['agent_id']}（{identity['machine_name']}）")
    print(f"身份已保存: {IDENTITY_FILE}")
    print("下一步: 云端后台管理 → Agent 管理，把该设备绑定到用户账号")
    print("=" * 50)


async def main():
    args = parse_args()
    if args.tray:
        from agent.tray import main as tray_main
        # 源码模式入口修复（2026-11-08）：--tray 已被本文件消费——tray.py
        # 的 argparse 不认识它（其 usage 只有 4 参数），不清掉必报
        # unrecognized arguments（exe 入口直接是 tray.py 故无此问题）
        sys.argv = [a for a in sys.argv if a != "--tray"]
        tray_main()
        return

    # vault 同步前台循环（CLI 模式显式启用；默认关——托盘模式随配置自动启）
    if args.vault_sync:
        identity = load_identity()
        server_url = args.server_url or identity.get("server_url") or "wss://cjyuanai.cn"
        agent_id = args.agent_id or str(identity.get("agent_id") or socket.gethostname())
        agent_token = args.agent_token or identity.get("agent_secret", "") or os.getenv("AGENT_TOKEN", "")
        from agent.vault_sync import build_loop_from_config, load_vault_config
        from utils.data_path import root_path
        cfg_path = os.path.join(root_path(), "data", "agent_config.json")
        loop = build_loop_from_config(cfg_path, agent_id, agent_token, server_url,
                                      status_cb=lambda s: logger.info("vault 同步: %s", s))
        if not loop:
            cfg = load_vault_config(cfg_path)
            if not (cfg.get("path") or "").strip():
                logger.error("未配置 vault 路径：请编辑 data/agent_config.json 的 vault.path 后重试")
            elif not cfg.get("enabled"):
                logger.error("vault 同步未启用：agent_config.json 的 vault.enabled=true 后重试")
            sys.exit(1)
        logger.info("vault 同步循环启动（Ctrl+C 退出）: %s", loop.vault_dir)
        loop.run_loop()
        return

    # 安装流程（注册后退出）
    if args.install:
        do_install(args.server_url or "wss://cjyuanai.cn", args.install)
        return

    # 机器模式：优先使用安装注册保存的身份（凭据优先级：命令行 > 身份文件 > AGENT_TOKEN 环境变量）
    identity = load_identity()
    server_url = args.server_url or identity.get("server_url") or "wss://cjyuanai.cn"

    _setup_agent_logging()

    # T61-C3 设备码配对（2026-12-10）：本机显示 6 位码 → 已登录网站输码
    # （cjyuanai.cn/device），本地轮询拿凭据——方向与安装码相反
    if not identity.get("agent_id") or not identity.get("agent_secret"):
        if args.agent_token or os.getenv("AGENT_TOKEN"):
            pass  # 显式凭据直连模式（开发联调）不需要配对
        else:
            print_pair_banner()
            identity = await pair_device(server_url, machine_name=socket.gethostname(),
                                         on_code=print_pair_code)
            if not identity:
                print("配对未完成，已退出——重新运行本命令可再次配对")
                return

    # 连接-凭据失效-重新配对-重连 循环（T61-C3：网站解绑后本地自动引导重新配对）
    while True:
        identity = load_identity()
        agent_id = args.agent_id or str(identity.get("agent_id") or socket.gethostname())
        agent_token = args.agent_token or identity.get("agent_secret", "") or os.getenv("AGENT_TOKEN", "")

        loop = asyncio.get_running_loop()
        stop = loop.create_future()
        repair = {"needed": False}

        def _shutdown():
            logger.info("收到退出信号，正在关闭...")
            stop.set_result(True)

        def _on_auth_rejected(code: str):
            logger.warning("云端拒绝设备凭据（HTTP %s）：设备已解绑或账号注销", code)
            repair["needed"] = True
            loop.call_soon_threadsafe(lambda: stop.done() or stop.set_result(True))

        handle = await run_agent(server_url=server_url, agent_id=agent_id,
                                 agent_token=agent_token, agent_name=args.agent_name,
                                 no_plan_executor=args.no_plan_executor,
                                 on_auth_rejected=_on_auth_rejected)

        # 优雅退出（兼容 Windows：add_signal_handler 不可用时退回到 signal.signal）
        _signal_ok = False
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, _shutdown)
                _signal_ok = True
            except NotImplementedError:
                pass
        if not _signal_ok:
            # Windows fallback: signal.signal + call_soon_threadsafe
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda s, f: loop.call_soon_threadsafe(_shutdown))

        try:
            await stop
        except asyncio.CancelledError:
            pass
        finally:
            await handle.shutdown()

        if not repair["needed"]:
            break
        if args.agent_token or os.getenv("AGENT_TOKEN"):
            logger.warning("显式凭据模式不自动重新配对，已退出")
            break
        print_pair_banner()
        identity = await pair_device(server_url, machine_name=socket.gethostname(),
                                     on_code=print_pair_code)
        if not identity:
            break
        # 配对成功 → 回到循环顶部重连

    logger.info("Agent 已退出")


class AgentHandle:
    """后台 Agent 的运行句柄（yuan 终端形态复用：同一进程内终端 + 云端联动）"""

    def __init__(self, client, plan_loop, connect_task):
        self._client = client
        self._plan_loop = plan_loop
        self._connect_task = connect_task

    @property
    def status(self) -> str:
        """云端连接状态（终端 TUI v3.0 状态栏 #36 2026-11-12）"""
        return getattr(self._client, "status", "offline")

    async def shutdown(self) -> None:
        if self._plan_loop:
            self._plan_loop.stop()
        await self._client.disconnect()
        self._connect_task.cancel()
        try:
            await self._connect_task
        except asyncio.CancelledError:
            pass


def _setup_agent_logging() -> None:
    from logging.handlers import RotatingFileHandler
    from utils.data_path import root_path
    log_dir = os.path.join(root_path(), "data", "logs")
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler(
                os.path.join(log_dir, "agent.log"),
                maxBytes=5 * 1024 * 1024, backupCount=5,
                encoding="utf-8",
            ),
        ],
    )
    logging.getLogger("websockets").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.WARNING)


# ── T61-C3 设备码配对 CLI 展示（2026-12-10）─────────────────────────────

def print_pair_banner():
    """首次配对提示横幅（CLI 形态；托盘形态由设置面板配对卡展示）"""
    print("=" * 52)
    print("本机尚未绑定小元AI 账号")
    print("请用已登录的手机或电脑打开:  cjyuanai.cn/device")
    print("输入下面出现的 6 位配对码（15 分钟内有效）")
    print("=" * 52)


def print_pair_code(code: str, expires_in: int, device_id: int):
    print()
    print(f"    配对码: {code}")
    print("    （输入后本机自动开始运行；码过期会自动换新）")
    print()


def agent_capabilities() -> list:
    """WS hello 能力清单：skill 注册表 + claude_code。claude_code 是本机
    Claude Code 桥接/终端 /claude 直连的观测键——/chat/cc-activity 过滤与
    前端 @面板点亮都认它（2026-11-12 真机：终端设备能力缺该键 → 执行观测
    右栏过滤掉本机条目显示离线）"""
    from skills import skill_registry
    caps = list(skill_registry.names)
    if "claude_code" not in caps:
        caps.append("claude_code")
    return caps


async def run_agent(*, server_url: str, agent_id: str, agent_token: str,
                    agent_name: str = "小元AI 本地 Agent",
                    no_plan_executor: bool = False,
                    on_auth_rejected=None) -> AgentHandle:
    """后台 Agent 启动（2026-10-25 从 main() 抽出——yuan 终端形态同进程复用：
    终端对话 + 云端 WebSocket 联动一体，不再是两个独立入口）。

    ws:// 护栏：仅 localhost/127.0.0.1 放行（本地联调）；远程明文一律拒绝。
    无身份（identity 缺失）时调用方应自行决定是否跳过。"""
    # S3.3：强制 wss（ws:// 仅允许 localhost/127.0.0.1；远程明文拒绝——
    # 本地联调免设环境变量，2026-10-25 收敛）
    from urllib.parse import urlparse as _urlparse
    _host = _urlparse(server_url).hostname or ""
    if server_url.startswith("ws://") and _host not in ("localhost", "127.0.0.1"):
        raise SystemExit(f"拒绝明文 ws:// 连接（{server_url}）：Agent 凭据经明文传输会被窃取；"
                         "云端连接请使用 wss:// 地址")

    capabilities = agent_capabilities()

    orchestrator = Orchestrator()
    # T30 P2-10 C4（2026-12-01）：声明 cloud_intent_v1 → 云端才为本端生成
    # 第一跳意图决策（本地 orchestrator 消费后转型执行体）
    from yuanai_core.pure.intent_router import AGENT_FEATURE_CLOUD_INTENT
    # T61-C2（2026-12-10）：作业队列客户端（长轮询取活）——云端无作业端点
    # （旧版本）时自动回退老 WS 协议
    client = AgentJobClient(
        server_url=server_url,
        agent_id=agent_id,
        agent_name=agent_name,
        capabilities=capabilities,
        agent_token=agent_token,
        features=[AGENT_FEATURE_CLOUD_INTENT],
    )

    # 三路分派：mode=claude → 本机 Claude Code 桥接；@指定子智能体 → 直接调
    # 对应 skill Agent（确定性路由，跳过统筹 LLM）；其余 → 统筹 Agent 意图路由
    from agent.claude_bridge import ClaudeBridgeHandler
    claude_handler = ClaudeBridgeHandler(server_url=server_url,
                                         agent_id=agent_id, agent_token=agent_token)

    # 三路分派与托盘模式共用 agent/route.py（2026-10-21 清洁8）
    from agent.route import make_route
    route = make_route(orchestrator, claude_handler)

    client.on_chat_request(route)
    # T61-C3：凭据被拒（解绑/注销/冻结）→ 回调触发重新配对循环（CLI/tray 各自接）
    if on_auth_rejected:
        client.on_auth_rejected(on_auth_rejected)
    # B1-12 停止联动：云端 stop 事件 → 终止该请求的脚本子进程
    client.on_stop_request(lambda rid: orchestrator.cancel_request(rid))
    # T26（2026-11-23）：工作台文件浏览器——本机三区数据 WS 入口
    from agent.workspace import handle_workspace_request
    client.on_workspace_request(handle_workspace_request)
    # T36（2026-12-04）：斜杠命令清单——web/手机输入框 / 浮层数据源
    # （只外发 name/description，本机路径不出网）
    from agent.bridge_interaction import command_entries
    from agent.cc_workspace import resolve_project_dir
    client.on_list_commands(lambda: [
        {"name": c["name"], "description": c["description"]}
        for c in command_entries(resolve_project_dir())
    ])
    # T56（2026-12-09）：项目工作台——云端 create/switch 项目 → 本机建文件夹/切目录
    from agent.cc_workspace import handle_project_request
    client.on_project_request(handle_project_request)
    # T37 C1（2026-12-04）：CC 工作目录查询/切换——注册在主客户端（原桥接
    # 进程注册，桥接不在线时 cwd 查询会答「未启用」；作业协议下云端 cwd RPC
    # 优先走本连接，主客户端必须自备）
    from agent.claude_bridge import _cwd_snapshot
    from agent.cc_workspace import set_project_dir

    def _on_set_cwd(path: str) -> dict:
        set_project_dir(path)  # 不合法抛 ValueError（客户端转 ok=False）
        return _cwd_snapshot()

    client.on_cwd_query(_cwd_snapshot)
    client.on_cwd_set(_on_set_cwd)

    # 把 orchestrator 的活动事件通过 WebSocket 实时上报
    orchestrator._on_activity = lambda ev: client.send_activity(ev)
    # 工具内的 progress 心跳等任意事件上报（如 Claude Code 长任务保活）
    orchestrator._on_event = lambda ev: client.send_event(ev)
    claude_handler._ws_send = client.send_event

    logger.info("=" * 50)
    logger.info("小元AI 本地 Agent 启动")
    logger.info("云端地址: %s", server_url)
    logger.info("Agent ID: %s", agent_id)
    logger.info("可用能力: %s", capabilities)
    logger.info("=" * 50)

    connect_task = asyncio.create_task(client.connect())

    # 计划执行器（手机定计划、电脑执行）：后台线程轮询云端队列，认领分步
    # 执行分析/采集任务；云端是唯一真相源，本机崩溃后看门狗自动续跑
    plan_loop = None
    if not no_plan_executor and agent_token and not str(agent_token).startswith("eyJ"):
        # 仅机器模式（agent_secret）可用：REST 端点校验设备凭据，JWT 旧模式会 401
        from agent.plan_executor import PlanExecutor
        http_base = server_url.replace("wss://", "https://").replace("ws://", "http://")
        plan_loop = PlanExecutor(agent_id=str(agent_id), agent_secret=agent_token,
                                 server_base=http_base)
        threading.Thread(target=plan_loop.run_loop, name="plan-executor", daemon=True).start()
        logger.info("计划执行器已启动（轮询 %s）", http_base)

    return AgentHandle(client, plan_loop, connect_task)


if __name__ == "__main__":
    asyncio.run(main())
