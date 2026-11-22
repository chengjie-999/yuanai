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
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0039_user_subscriptions"
down_revision = "0038_candidate_notes"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "user_subscriptions" not in insp.get_table_names():
        op.create_table(
            "user_subscriptions",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer, nullable=False, index=True),
            sa.Column("plan_key", sa.String(32), nullable=False, server_default=""),
            sa.Column("plan_name", sa.String(64), nullable=False, server_default=""),
            sa.Column("price_paid", sa.Numeric(8, 2), nullable=False, server_default=text("0")),
            sa.Column("included_calls", sa.Integer, nullable=False, server_default=text("0")),
            sa.Column("calls_used", sa.Integer, nullable=False, server_default=text("0")),
            sa.Column("start_time", sa.TIMESTAMP, nullable=False,
                      server_default=text("CURRENT_TIMESTAMP")),
            sa.Column("expire_time", sa.TIMESTAMP, nullable=True, index=True),
            sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        )
    if "subscription_purchases" not in insp.get_table_names():
        op.create_table(
            "subscription_purchases",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer, nullable=False, index=True),
            sa.Column("plan_key", sa.String(32), nullable=False, server_default=""),
            sa.Column("plan_name", sa.String(64), nullable=False, server_default=""),
            sa.Column("price", sa.Numeric(8, 2), nullable=False, server_default=text("0")),
            sa.Column("create_time", sa.TIMESTAMP, nullable=False,
                      server_default=text("CURRENT_TIMESTAMP")),
        )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "subscription_purchases" in insp.get_table_names():
        op.drop_table("subscription_purchases")
    if "user_subscriptions" in insp.get_table_names():
        op.drop_table("user_subscriptions")
