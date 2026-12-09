"""T54 内容安全（2026-12-09）：ai_chat_reports 扩展——
message_id（定位消息）/ level（1低2中3高4极高）/ hits（命中词）/ auto_freeze_days（自动冻结天数）

幂等纪律（docs/lessons.md #1）：表/列全部 inspect 守卫，任何中间态重启自愈。"""

from alembic import op
import sqlalchemy as sa

revision = "0043_moderation_columns"
down_revision = "0042_agent_calls"


def upgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "ai_chat_reports" not in insp.get_table_names():
        return  # 全新部署走 create_all，跳过
    cols = {c["name"] for c in insp.get_columns("ai_chat_reports")}
    if "message_id" not in cols:
        op.add_column("ai_chat_reports",
                      sa.Column("message_id", sa.String(36), nullable=True))
    if "level" not in cols:
        op.add_column("ai_chat_reports",
                      sa.Column("level", sa.Integer, nullable=False, server_default="0"))
    if "hits" not in cols:
        op.add_column("ai_chat_reports",
                      sa.Column("hits", sa.String(300), nullable=False, server_default=""))
    if "auto_freeze_days" not in cols:
        op.add_column("ai_chat_reports",
                      sa.Column("auto_freeze_days", sa.Integer, nullable=False, server_default="0"))


def downgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "ai_chat_reports" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("ai_chat_reports")}
    for name in ("auto_freeze_days", "hits", "level", "message_id"):
        if name in cols:
            op.drop_column("ai_chat_reports", name)
