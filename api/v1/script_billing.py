"""分析技能包计费（0037，2026-11-19 盈利第一批）。

规则（settings.SCRIPT_BILLING 热配置）：
- enabled=False → 全量放行（免费期/回滚开关）
- 免费额度内（累计 free_quota 次，Redis INCR 计数）→ 放行 + 记账 price=0
- 额度用尽 → 余额（收款 − 系数成本，与欠费口径同源）≥ 单价 → 扣费放行 + 记账
- 余额不足 → 拒绝（人话 reason，Agent 侧转述给模型引导充值）
原则：免费额度「刚好不够用」、绝不给无限量、失败不影响链路（Redis 异常放行）。
"""
import logging

logger = logging.getLogger(__name__)


def _billing_cfg() -> dict:
    from config.settings import SCRIPT_BILLING
    return {
        "enabled": bool(SCRIPT_BILLING.get("enabled", True)),
        "free_quota": int(SCRIPT_BILLING.get("free_quota", 2)),
        "price": round(float(SCRIPT_BILLING.get("price", 9.9)), 2),
    }


def _user_balance(db, uid: int) -> float:
    """余额 = 收款 − billed（与 _check_arrears 同口径；异常 → 0）"""
    try:
        paid = db.user_paid_totals([uid]).get(uid, 0.0)
        cost = db.query_user_cost(uid)
        return round(paid - float(cost.get("billed_total", 0)), 6)
    except Exception:
        return 0.0


def check_script_access(uid: int, script_name: str = "") -> dict:
    """脚本执行前的额度/计费检查（记账在本函数内完成——调用方拿到
    allowed=True 即已扣费/扣额度）。返回字段：
    {allowed, reason, enabled, free_quota, free_used, price, balance}"""
    from db.session import get_db

    db = get_db()
    cfg = _billing_cfg()
    base = {"enabled": cfg["enabled"], "free_quota": cfg["free_quota"],
            "price": cfg["price"], "free_used": 0, "balance": 0.0, "reason": ""}
    if not cfg["enabled"]:
        base["allowed"] = True
        return base

    # 免费额度：Redis INCR 原子消耗（Redis 异常 → 放行，计费护栏不炸链路）
    free_used = 0
    try:
        from db.redis_client import get_redis
        rds = get_redis()
        free_used = int(rds.incr(f"script_free:{uid}") or 0)
    except Exception:
        base["allowed"] = True
        base["reason"] = "redis_unavailable_fail_open"
        return base

    if free_used <= cfg["free_quota"]:
        db.record_script_call(uid, script_name, 0.0)  # 免费调用也记账（后台可看用量）
        base.update(allowed=True, free_used=free_used)
        return base

    # 超额度：回退这次免费计数（不消耗），走付费
    try:
        from db.redis_client import get_redis
        get_redis().decr(f"script_free:{uid}")
    except Exception:
        pass
    balance = _user_balance(db, uid)
    base.update(free_used=cfg["free_quota"], balance=balance)
    if balance >= cfg["price"]:
        db.record_script_call(uid, script_name, cfg["price"])
        base.update(allowed=True, balance=round(balance - cfg["price"], 2))
        return base
    base.update(allowed=False, reason="insufficient")
    return base
