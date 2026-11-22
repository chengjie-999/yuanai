# -*- coding: utf-8 -*-
"""订阅档（0039，2026-11-21 盈利第二批；方案 plans/monetization-2026-11.md
第二步「订阅 + 用量混合」：低月费含额度 + 超额按用量）

档位配置在 models.json `_billing.subscriptions`（后台「计费卡」热改，settings
兜底默认两档）。购买=扣余额（余额=收款−billed，订阅费经 subscription_purchases
并入 billed）；续费/换档=到期顺延 + 额度累加。active 订阅时脚本调用优先消耗
订阅额度（script_billing.check_script_access 第一优先级），过期回落按次。

端点：
- GET  /auth/subscriptions               我的订阅（active）+ 档位清单 + 余额
- POST /auth/subscriptions/purchase      购买/续费（扣余额，不足 402 人话）
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1", tags=["subscriptions"])


class PurchaseBody(BaseModel):
    plan: str = ""  # 档位 key


def _balance(db, uid: int) -> float:
    from api.v1.script_billing import _user_balance
    return _user_balance(db, uid)


@router.get("/auth/subscriptions")
async def my_subscriptions(request: Request):
    """我的订阅：active 状态（剩余额度/到期）+ 档位清单 + 余额 + 购买记录"""
    uid = getattr(request.state, "user_id", None)
    from config.settings import subscription_tiers
    from db.session import get_db

    db = get_db()
    return {"active": db.get_active_subscription(uid),
            "tiers": subscription_tiers(),
            "balance": round(_balance(db, uid), 2),
            "purchases": db.list_subscription_purchases(uid)}


@router.post("/auth/subscriptions/purchase")
async def purchase_subscription(body: PurchaseBody, request: Request):
    """购买/续费订阅（T23-P1 2026-11-22 原子化）：锁行 → 事务内校验余额 →
    落账单 + 订阅 upsert 一次提交——并发购买不再双双通过校验超额扣款。
    余额不足 402（前端引导去充值）。"""
    uid = getattr(request.state, "user_id", None)
    from config.settings import subscription_tiers
    from db.session import get_db

    db = get_db()
    tier = next((t for t in subscription_tiers() if t.get("key") == body.plan), None)
    if tier is None:
        raise HTTPException(status_code=400, detail="订阅档位不存在")

    price = float(tier.get("price", 0))
    if price <= 0:
        raise HTTPException(status_code=400, detail="档位定价异常")

    try:
        sub, balance = db.purchase_subscription_atomic(
            uid, tier, int(tier.get("duration_days", 30)), price)
    except Exception:
        raise HTTPException(status_code=500, detail="订阅购买失败，余额未扣——请稍后重试")

    if sub is None:
        raise HTTPException(status_code=402,
                            detail=f"余额不足：本档需 ¥{price:.2f}，当前余额 ¥{balance:.2f}——请先充值")

    return {"active": sub, "balance": round(balance, 2)}
