# -*- coding: utf-8 -*-
"""T61-C3 设备码配对（本地侧，2026-12-10）：RFC 8628 Device Flow 同款——
码从本地「长」出来（POST /pair/init），用户在已登录网站输码
（cjyuanai.cn/device），本地 5s 轮询（POST /pair/poll）拿 agent_secret。

与安装码方向相反：不需要从网站拷码到本地。CLI 打印码+网址；托盘模式由
tray 接管 on_code 回调 → 设置面板显示配对卡（码+网址+状态）。

流程：init → 显示码 → poll 循环（pending 5s 一次；expired/locked/invalid
重新 init 换新码）→ bound 保存身份文件返回。网络异常退避重试不退出。
"""
import asyncio
import json
import logging
import socket
import urllib.request

logger = logging.getLogger("agent.pairing")

PAIR_POLL_INTERVAL = 5.0    # RFC 8628 同款 5s 轮询
PAIR_TIMEOUT = 30 * 60      # 整体配对窗口上限（到点退出，由调用方决定重来）


def _http_base(server_url: str) -> str:
    # 2026-12-12 审查修复：wss 护栏下沉——远程 ws:// 明文拒绝（设备密钥会
    # 经 HTTP 明文传输）；localhost 例外保留本地联调（与 run_agent 同口径）
    from urllib.parse import urlparse as _urlparse
    _host = _urlparse(server_url).hostname or ""
    if server_url.startswith("ws://") and _host not in ("localhost", "127.0.0.1"):
        raise SystemExit(f"拒绝明文 ws:// 连接（{server_url}）：Agent 凭据经明文传输会被窃取；"
                         "云端连接请使用 wss:// 地址")
    return server_url.replace("wss://", "https://").replace("ws://", "http://")


def _post_json(url: str, payload: dict, timeout: float = 15.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


async def pair_device(server_url: str, machine_name: str = "",
                      on_code=None, poll_interval: float = PAIR_POLL_INTERVAL,
                      total_timeout: float = PAIR_TIMEOUT) -> dict | None:
    """设备码配对主流程（CLI / tray 共用）：成功返回身份 dict 并已落盘；
    总超时/被取消返回 None。on_code(pair_code, expires_in, device_id) 每次
    生成/换新码时回调（展示层用它渲染配对卡）。"""
    from agent.main import save_identity

    machine = machine_name or socket.gethostname()
    base = _http_base(server_url)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + total_timeout
    attempt = 0
    while True:
        if loop.time() >= deadline:
            logger.warning("配对超时（%s 分钟）未绑定，退出", int(total_timeout / 60))
            return None
        attempt += 1
        # ① init：拿码（同机器名复用行轮换码；网络失败退避重试）
        try:
            d = await asyncio.to_thread(
                _post_json, f"{base}/api/v1/agent/pair/init", {"machine_name": machine})
        except Exception as e:
            logger.warning("配对初始化失败（第 %s 次）: %s", attempt, str(e)[:120])
            await asyncio.sleep(min(10, 2 * attempt))
            continue
        device_id, code = d["device_id"], d["pair_code"]
        expires_in = d.get("expires_in", 900)
        logger.info("配对码已生成: device=%s（15 分钟有效）", device_id)
        if on_code:
            try:
                on_code(code, expires_in, device_id)
            except Exception as e:
                logger.warning("配对码回调异常: %s", str(e)[:120])

        # ② poll 循环：pending 等待；bound 保存身份；expired/locked/invalid
        #    重新 init 换新码
        while True:
            if loop.time() >= deadline:
                return None
            try:
                await asyncio.sleep(poll_interval)
                r = await asyncio.to_thread(
                    _post_json, f"{base}/api/v1/agent/pair/poll",
                    {"device_id": device_id, "pair_code": code})
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning("配对轮询失败: %s", str(e)[:120])
                await asyncio.sleep(2)
                continue
            status = r.get("status", "")
            if status == "pending":
                continue
            if status == "bound":
                identity = {
                    "server_url": server_url,
                    "agent_id": str(r["agent_id"]),
                    "agent_secret": r["agent_secret"],
                    "machine_name": r.get("machine_name", machine),
                }
                save_identity(identity)
                logger.info("配对成功: device=%s", identity["agent_id"])
                return identity
            if status in ("expired", "locked", "invalid"):
                logger.info("配对码已失效（%s），重新生成", status)
                break  # 重新 init 换新码
            logger.warning("未知配对状态: %s", status)
