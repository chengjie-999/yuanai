"""消息表归档（T62 阶段 0，2026-12-10）：N 月无活动会话整体搬冷表 ai_chat_archive，
热表 ai_chat 只留近期消息。读路径 db.get_chats 热冷合并，网页回看不受影响。

口径（业界冷热分离同款）：
- 按「会话最后活跃时间」选冷会话（ChatSession.update_time < 现在 - N 月），
  整会话消息转移——会话要么全热要么全冷，不会半截历史。
- 冷表主键 = 原 ai_chat.id → 重复归档天然跳过（幂等，任意中间态重启自愈）。
- 默认 dry-run 只打印计划；--apply 才动数据。按会话分批事务提交。

用法（服务器/本机均可）：
    python scripts/archive_messages.py                  # 演练：打印将归档哪些会话
    python scripts/archive_messages.py --months 3       # 3 个月前无活动的会话
    python scripts/archive_messages.py --apply          # 真正执行（建议谷时段）
    python scripts/archive_messages.py --apply --limit 50   # 每次最多归档 50 个会话

触发口径（docs/audit-weekly.md 周审查 + /health 预警）：单表行数逼近
CHAT_TABLE_WARN_ROWS 时才需要跑；平时不用动。

时区口径：MySQL TIMESTAMP 按服务器时区存取——云服务器是 UTC，本脚本按
datetime.utcnow() 计算截止点，与云端一致；本机 MySQL（北京时区）存在 8 小时
判定漂移，仅影响本地演练，不影响线上归档正确性。
"""
import argparse
import logging
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("archive_messages")

# 每会话归档时按 id 段分批搬运（大会话一次 INSERT..SELECT 内存/锁压力可控）
_CHUNK = 2000


def _plan(db, months: int, limit: int) -> list:
    """选冷会话（update_time < 截止点），按最旧在前排序，返回 (sid, 消息数) 列表"""
    from sqlalchemy import text
    cutoff = datetime.utcnow() - timedelta(days=months * 30)
    with db.session() as sess:
        rows = sess.execute(text(
            "SELECT s.session_id, s.update_time,"
            " (SELECT COUNT(*) FROM ai_chat c WHERE c.session_id = s.session_id) AS n"
            " FROM chat_session s"
            " WHERE s.update_time < :cutoff AND s.is_main = 0"
            " ORDER BY s.update_time ASC LIMIT :lim"
        ), {"cutoff": cutoff, "lim": limit}).fetchall()
    # is_main=0：置顶主对话长期活跃但也可能 6 个月不动——主对话是用户入口，
    # 归档后照常可读（读路径合并），但为稳妥主对话不归档（行数占比极小）
    return [(r[0], int(r[2] or 0)) for r in rows]


def _move_session(db, sid: str) -> int:
    """单会话归档：INSERT..SELECT 搬冷表 → 删热行（按 id 段分批，事务内）"""
    from sqlalchemy import text
    moved = 0
    with db.session() as sess:
        max_id = sess.execute(text(
            "SELECT COALESCE(MAX(id), 0) FROM ai_chat WHERE session_id = :sid"),
            {"sid": sid}).scalar()
        lo = 0
        while lo < max_id:
            hi = lo + _CHUNK
            # 冷表 id 主键冲突 = 已归档过 → ODKU 空操作跳过（幂等）。
            # SELECT 列带源表别名——未限定列名会被 MySQL 先解析到目标表 →
            # "Column 'id' ambiguous"；ODKU 用 VALUES(id)（8.0 弃用告警但仍
            # 工作；目标表别名语法本机 8.0.30 实测不兼容，弃用）
            sess.execute(text(
                "INSERT INTO ai_chat_archive"
                " (id, session_id, role, content, images, sender, recipient,"
                "  turn, type, aigc, msg_id, create_time, archived_at)"
                " SELECT c.id, c.session_id, c.role, c.content, c.images,"
                "        c.sender, c.recipient, c.turn, c.type, c.aigc,"
                "        c.msg_id, c.create_time, NOW()"
                " FROM ai_chat c"
                " WHERE c.session_id = :sid AND c.id > :lo AND c.id <= :hi"
                " ON DUPLICATE KEY UPDATE id = VALUES(id)"
            ), {"sid": sid, "lo": lo, "hi": hi})
            deleted = sess.execute(text(
                "DELETE FROM ai_chat WHERE session_id = :sid"
                " AND id > :lo AND id <= :hi"
            ), {"sid": sid, "lo": lo, "hi": hi}).rowcount
            sess.commit()
            moved += deleted or 0
            lo = hi
    return moved


def main():
    ap = argparse.ArgumentParser(description="消息表归档（冷热分离，读路径自动合并）")
    ap.add_argument("--months", type=int, default=6, help="N 月无活动的会话归档（默认 6）")
    ap.add_argument("--limit", type=int, default=500, help="每次最多归档会话数（默认 500）")
    ap.add_argument("--apply", action="store_true", help="真正执行（缺省为演练）")
    args = ap.parse_args()

    from db.session import get_db
    db = get_db()

    plan = _plan(db, args.months, args.limit)
    total = sum(n for _, n in plan)
    logger.info("冷会话 %s 个 / 消息 %s 条（%s 个月无活动；%s）",
                len(plan), total, args.months, "执行" if args.apply else "演练")
    for sid, n in plan[:20]:
        logger.info("  %s … %s 条", sid[:13], n)
    if len(plan) > 20:
        logger.info("  … 其余 %s 个会话略", len(plan) - 20)
    if not args.apply:
        logger.info("演练结束（未动数据）。确认无误后加 --apply 执行")
        return
    if not plan:
        logger.info("没有可归档的会话")
        return
    done = 0
    for sid, n in plan:
        try:
            _move_session(db, sid)
            done += 1
        except Exception as e:
            logger.error("会话 %s 归档失败: %s", sid, str(e)[:200])
    logger.info("完成：%s/%s 个会话已归档", done, len(plan))


if __name__ == "__main__":
    main()
