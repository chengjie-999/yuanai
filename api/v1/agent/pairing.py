# -*- coding: utf-8 -*-
"""T61-C3 设备码配对（2026-12-10）：RFC 8628 Device Flow 同款（GitHub CLI /
VSCode tunnel 业界共识）——方向与安装码相反：码从本地「长」出来，用户在
已登录网站输码（cjyuanai.cn/device），本地轮询拿 agent_secret。

设计（方案 plans/cloud-local-connection-v2-2026-12.md）：
- POST /pair/init   本地首启：创建待配对设备行 → 6 位码 + 15 分钟过期（同
  机器名未过期的待配对行复用轮换码，防刷库者无限建行）
- POST /pair/poll   本地 5s 轮询：pending / bound（发 secret 后**一次性消费清码**，
  2026-12-12 审查加固——码永久保留=永久设备凭据风险）/ expired /
  locked（错 5 次码作废）/ invalid（统一文案防 oracle）
- POST /pair/confirm 网站侧（JWT）：输码绑定 → 生成 agent_secret；码即查询键，
  绑定成功即消费（pair_expires 清空，码保留供本地最后一次 poll 自证后清空）
- POST /pair/unbind 解绑（换绑=解绑后本地重新配对；旧 secret 作废 → 本地
  401 → 自动进入重新配对）；GET /pair/devices 设备清单
- 安全：6 位码空间 10^6 × 15 分钟窗口 × 全局限流 × 错误统一文案——
  枚举不可行（方案风险表口径）；pair_failed 5 次锁定（poll 侧，防偷 device_id
  爆破）；init 走 auth 严格限流（防刷行）
"""
import logging
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent/pair", tags=["agent"])

PAIR_CODE_TTL = 15 * 60      # 配对码有效期（RFC 8628 同款 15 分钟）
PAIR_MAX_FAILED = 5          # 连续输错 5 次 → 码作废（locked）
PAIR_CODE_LEN = 6            # 6 位数字码（10^6 空间，短窗口内枚举不可行）
# 已配对后码保留（expires 清空）供本地最后一次 poll 自证——poll 只对
# 「持有码者」发 secret（防按 device_id 猜数冒领），发完一次性清码
#（2026-12-12 审查加固：永久保留=泄露即永久设备凭据）
PAIR_STALE_DAYS = 1          # 过期未绑定的配对行保留 1 天后清理（job_sweeper 扫）


class PairInitRequest(BaseModel):
    machine_name: str = ""


class PairPollRequest(BaseModel):
    device_id: int
    pair_code: str


class PairConfirmRequest(BaseModel):
    code: str


class PairUnbindRequest(BaseModel):
    device_id: int


def _new_pair_code() -> str:
    return f"{secrets.randbelow(10 ** PAIR_CODE_LEN):0{PAIR_CODE_LEN}d}"


def _now():
    return datetime.utcnow()


@router.post("/init")
async def pair_init(req: PairInitRequest):
    """本地首启（公开路径，无凭据）：创建待配对设备行，返回 6 位码。

    同机器名且仍在有效期内的待配对行复用（轮换码+重置失败计数）——
    正常重试不产生新行，也杜绝刷库者每请求建行。"""
    from db.session import get_db, AgentDevice

    machine = (req.machine_name or "").strip()[:64]
    db = get_db()
    try:
        with db.session() as sess:
            dev = None
            if machine:
                dev = (sess.query(AgentDevice)
                       .filter(AgentDevice.agent_secret == "",
                               AgentDevice.machine_name == machine,
                               AgentDevice.pair_expires > _now())
                       .first())
            if dev is None:
                # install_code 列 NOT NULL unique——配对流程无安装码，
                # 生成内部占位码（永不外发）
                dev = AgentDevice(install_code="PAIR-" + secrets.token_hex(12).upper(),
                                  agent_secret="", machine_name=machine)
                sess.add(dev)
            dev.pair_code = _new_pair_code()
            dev.pair_expires = _now() + timedelta(seconds=PAIR_CODE_TTL)
            dev.pair_failed = 0
            sess.commit()
            return {"device_id": dev.id, "pair_code": dev.pair_code,
                    "expires_in": PAIR_CODE_TTL}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("配对码生成失败: %s", e)
        raise HTTPException(status_code=500, detail="配对初始化失败，请稍后重试")


@router.post("/poll")
async def pair_poll(req: PairPollRequest):
    """本地轮询（公开路径）：pending / bound / expired / locked / invalid。

    - bound：已绑定且码匹配 → 发 agent_secret（码在绑定后保留即为此）
    - 码不匹配：pair_failed+1，满 5 次码作废（locked）——防偷 device_id 爆破
    - 设备不存在/码不对统一 invalid（防枚举 oracle）"""
    from db.session import get_db, AgentDevice

    db = get_db()
    with db.session() as sess:
        dev = sess.query(AgentDevice).filter_by(id=req.device_id).first()
        if dev is None:
            return {"status": "invalid"}
        if dev.agent_secret:
            # 已绑定：码自证后发凭据——一次性消费：发完即清码（2026-12-12 每周
            # 审查修复：码此前永久保留，泄露的 6 位码=永久设备凭据→冒充设备
            # poll 拿 secret→换用户 JWT→账号接管）
            if dev.pair_code and secrets.compare_digest(dev.pair_code, req.pair_code):
                dev.pair_code = ""
                sess.commit()
                return {"status": "bound", "agent_id": dev.id,
                        "agent_secret": dev.agent_secret,
                        "machine_name": dev.machine_name}
            # 码不匹配：同 pending 口径计数锁定（防 bound 窗口期爆破；
            # 码已消费后 pair_code 为空，直接 invalid 无计数）
            if dev.pair_code:
                dev.pair_failed = (dev.pair_failed or 0) + 1
                if dev.pair_failed >= PAIR_MAX_FAILED:
                    dev.pair_code = ""
                    sess.commit()
                    logger.warning("已绑定设备配对码错误 5 次已作废: device=%s", dev.id)
                    return {"status": "locked"}
                sess.commit()
            return {"status": "invalid"}
        if not dev.pair_code or not dev.pair_expires or dev.pair_expires <= _now():
            return {"status": "expired"}
        if not secrets.compare_digest(dev.pair_code, req.pair_code):
            dev.pair_failed = (dev.pair_failed or 0) + 1
            if dev.pair_failed >= PAIR_MAX_FAILED:
                dev.pair_code = ""
                dev.pair_expires = None
                sess.commit()
                logger.warning("配对码错误 5 次已作废: device=%s", dev.id)
                return {"status": "locked"}
            sess.commit()
            return {"status": "invalid"}
        remaining = int((dev.pair_expires - _now()).total_seconds())
        return {"status": "pending", "expires_in": max(remaining, 0)}


@router.post("/confirm")
async def pair_confirm(request: Request, req: PairConfirmRequest):
    """网站侧输码绑定（JWT 登录）：码即查询键——命中未绑定的有效码 →
    归属当前用户 + 生成 agent_secret；码消费（expires 清空，码保留供 poll
    自证）。不存在/已绑定/过期统一文案（防枚举）。"""
    from api.v1.middleware import require_user
    from api.v1.agent.router import invalidate_bind_cache
    from config.settings import AGENT_MAX_DEVICES_PER_USER
    from db.session import get_db, AgentDevice

    uid = require_user(request)
    code = (req.code or "").strip()
    if not code:
        raise HTTPException(status_code=400, detail="请输入配对码")
    db = get_db()
    try:
        with db.session() as sess:
            dev = (sess.query(AgentDevice)
                   .filter(AgentDevice.pair_code == code,
                           AgentDevice.agent_secret == "",
                           AgentDevice.pair_expires > _now())
                   .first())
            if dev is None:
                raise HTTPException(status_code=400, detail="配对码无效或已过期")
            bound_count = (sess.query(AgentDevice)
                           .filter(AgentDevice.user_id == uid,
                                   AgentDevice.agent_secret != "")
                           .count())
            if bound_count >= AGENT_MAX_DEVICES_PER_USER:
                raise HTTPException(
                    status_code=400,
                    detail=f"已绑定 {bound_count} 台设备（上限 "
                           f"{AGENT_MAX_DEVICES_PER_USER} 台）——请先解绑旧设备")
            dev.user_id = uid
            dev.agent_secret = secrets.token_hex(32)
            dev.enabled = 1
            dev.pair_expires = None   # 码已消费；pair_code 保留供 poll 自证
            dev.pair_failed = 0
            dev.last_seen = _now()
            sess.commit()
            invalidate_bind_cache(uid)
            logger.info("设备配对绑定: device=%s user=%s", dev.id, uid)
            return {"ok": True, "device_id": dev.id,
                    "machine_name": dev.machine_name}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("设备配对绑定失败: %s", e)
        raise HTTPException(status_code=500, detail="绑定失败，请稍后重试")


@router.post("/unbind")
async def pair_unbind(request: Request, req: PairUnbindRequest):
    """解绑（换绑=解绑后本地重新配对）：清归属 + 作废旧 secret——本地凭据
    立刻失效（401 → 本地自动进入重新配对）；行保留（本地再 init 时复用）。"""
    from api.v1.middleware import require_user
    from api.v1.agent.router import invalidate_bind_cache
    from db.session import get_db, AgentDevice

    uid = require_user(request)
    db = get_db()
    with db.session() as sess:
        dev = sess.query(AgentDevice).filter_by(id=req.device_id).first()
        if dev is None or dev.user_id != uid:
            raise HTTPException(status_code=404, detail="设备不存在或不属于当前账号")
        dev.user_id = None
        dev.agent_secret = ""
        dev.pair_code = ""
        dev.pair_expires = None
        sess.commit()
        invalidate_bind_cache(uid)
        logger.info("设备解绑: device=%s user=%s", dev.id, uid)
        return {"ok": True}


@router.get("/devices")
async def pair_devices(request: Request):
    """绑定设备清单（网站「本地 Agent」页）：解绑按钮按 device_id 调用 unbind"""
    from api.v1.middleware import require_user
    from db.session import get_db, AgentDevice

    uid = require_user(request)
    db = get_db()
    with db.session() as sess:
        devs = (sess.query(AgentDevice)
                .filter(AgentDevice.user_id == uid,
                        AgentDevice.agent_secret != "")
                .all())
        return {"devices": [
            {"device_id": d.id, "machine_name": d.machine_name or f"设备{d.id}",
             "enabled": bool(d.enabled),
             "last_seen": d.last_seen.isoformat() if d.last_seen else ""}
            for d in devs
        ]}


def sweep_stale_pair_rows():
    """清理过期未绑定的配对行（防 init 刷行累积）——挂 job_sweeper 周期调用。
    仅动配对流程产生的行（pair_expires 非空且过期 >1 天、未注册消费）。"""
    from db.session import get_db, AgentDevice
    db = get_db()
    try:
        with db.session() as sess:
            stale = (sess.query(AgentDevice)
                     .filter(AgentDevice.agent_secret == "",
                             AgentDevice.pair_expires.isnot(None),
                             AgentDevice.pair_expires < _now() - timedelta(days=PAIR_STALE_DAYS))
                     .all())
            for dev in stale:
                sess.delete(dev)
            sess.commit()
            if stale:
                logger.info("清理过期配对行: %d 行", len(stale))
    except Exception as e:
        logger.warning("配对行清理失败: %s", e)
