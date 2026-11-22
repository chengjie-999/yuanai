"""0037: script_calls 脚本调用计费表（2026-11-19 盈利落地第一批「分析技能包付费档」）

幂等纪律：表已存在跳过。脚本在本机 Agent 执行（无上游 token 成本），
计费=按次售价（免费额度内 price=0 也记账，后台可看脚本用量）；
query_user_cost 的 billed 口径并入此表——欠费阈值检查自动涵盖脚本消费。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0037_script_calls"
down_revision = "0036_login_attempt_audit"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "script_calls" in insp.get_table_names():
        return
    op.create_table(
        "script_calls",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer, nullable=False, index=True),
        sa.Column("script_name", sa.String(64), nullable=False, server_default=""),
        sa.Column("price", sa.Numeric(8, 2), nullable=False, server_default=text("0")),
        sa.Column("create_time", sa.TIMESTAMP, nullable=False,
                  server_default=text("CURRENT_TIMESTAMP")),
    )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "script_calls" in insp.get_table_names():
        op.drop_table("script_calls")
