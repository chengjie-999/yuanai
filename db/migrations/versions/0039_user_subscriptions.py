"""0039: user_subscriptions 订阅表 + subscription_purchases 订阅购买记账表
（2026-11-21 盈利第二批「订阅档」；方案 plans/monetization-2026-11.md 第二步）

- user_subscriptions：用户订阅状态——active 时脚本调用优先消耗订阅额度
  （included_calls 内免费，calls_used CAS 原子递增）；续费/换档=到期时间
  顺延 + 额度累加；过期自然回落免费额度/按次扣费
- subscription_purchases：订阅费账单（余额=收款−billed，订阅费必须进
  billed 才扣得动余额）——query_user_cost 的 billed 口径并入此表，
  欠费阈值自动涵盖订阅消费

幂等纪律：表已存在跳过（迁移幂等，见 CLAUDE.md 数据库迁移节）。
"""

from alembic import op
from sqlalchemy import inspect, text

revision = "0039_user_subscriptions"
down_revision = "0038_candidate_notes"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "user_subscriptions" not in insp.get_table_names():
        op.create_table(
            "user_subscriptions",
            op.Column("id", op.Integer, primary_key=True, autoincrement=True),
            op.Column("user_id", op.Integer, nullable=False, index=True),
            op.Column("plan_key", op.String(32), nullable=False, server_default=""),
            op.Column("plan_name", op.String(64), nullable=False, server_default=""),
            op.Column("price_paid", op.Numeric(8, 2), nullable=False, server_default=text("0")),
            op.Column("included_calls", op.Integer, nullable=False, server_default=text("0")),
            op.Column("calls_used", op.Integer, nullable=False, server_default=text("0")),
            op.Column("start_time", op.TIMESTAMP, nullable=False,
                      server_default=text("CURRENT_TIMESTAMP")),
            op.Column("expire_time", op.TIMESTAMP, nullable=True, index=True),
            op.Column("status", op.String(16), nullable=False, server_default="active"),
        )
    if "subscription_purchases" not in insp.get_table_names():
        op.create_table(
            "subscription_purchases",
            op.Column("id", op.Integer, primary_key=True, autoincrement=True),
            op.Column("user_id", op.Integer, nullable=False, index=True),
            op.Column("plan_key", op.String(32), nullable=False, server_default=""),
            op.Column("plan_name", op.String(64), nullable=False, server_default=""),
            op.Column("price", op.Numeric(8, 2), nullable=False, server_default=text("0")),
            op.Column("create_time", op.TIMESTAMP, nullable=False,
                      server_default=text("CURRENT_TIMESTAMP")),
        )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "subscription_purchases" in insp.get_table_names():
        op.drop_table("subscription_purchases")
    if "user_subscriptions" in insp.get_table_names():
        op.drop_table("user_subscriptions")
