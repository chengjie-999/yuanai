# -*- coding: utf-8 -*-
"""T44 生态模型模拟端点（2026-12-06）。

POST /api/v1/simulation/run —— 云端受控模拟（T39 后普通用户无本地 Agent，
模拟必须在云端可跑；纯计算函数调用非通用 exec，方案 D2=A）。

护栏（成本护栏纪律）：
- 登录鉴权（站点惯例 request.state.user_id）
- 计费护栏：check_script_access 独立免费额度池 sim_free（订阅/免费/付费
  三档，Redis 异常放行）——先参数校验后计费（参数错不扣费）
- 参数白名单/资源上限/超时：引擎内 fail-closed（yuanai_core/pure/ecosim.py）
- 输出截断：引擎保证 series ≤500 点、frames ≤60 帧、数值四舍五入
"""
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from yuanai_core.pure.ecosim import (SimError, run_lv, run_wolf_sheep,
                                     validate_params)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/simulation", tags=["simulation"])

MODELS = {"lv": run_lv, "wolf-sheep": run_wolf_sheep}
MODEL_NAMES = {"lv": "Lotka-Volterra 捕食者-猎物模型", "wolf-sheep": "狼羊草空间模拟"}


class SimulationRequest(BaseModel):
    model: str = Field(..., description="lv | wolf-sheep")
    params: dict = Field(default_factory=dict, description="参数（白名单校验，缺省用默认值）")
    seed: int | None = Field(default=None, description="随机种子（缺省 1，确定性可复现）")


@router.post("/run")
def run_simulation(payload: SimulationRequest, request: Request):
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="请先登录")
    if payload.model not in MODELS:
        raise HTTPException(status_code=400,
                            detail=f"未知模型：{payload.model}（可选 lv / wolf-sheep）")
    # 先参数校验（纯计算零成本，参数错不扣费）→ 再计费 → 再运行
    try:
        validate_params(payload.model, payload.params)
        if payload.seed is not None:
            int(payload.seed)  # 引擎内 _check_seed 会再校验范围
    except (SimError, TypeError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    from api.v1.script_billing import check_script_access
    acc = check_script_access(uid, script_name=f"simulation:{payload.model}",
                              quota_key="sim_free")
    if not acc["allowed"]:
        raise HTTPException(status_code=402,
                            detail="免费模拟次数已用完且余额不足，请充值后再试")

    try:
        seed = 1 if payload.seed is None else payload.seed
        return MODELS[payload.model](payload.params, seed=seed)
    except SimError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        logger.exception("simulation run failed model=%s", payload.model)
        raise HTTPException(status_code=500, detail="模拟运行失败，请稍后重试")
