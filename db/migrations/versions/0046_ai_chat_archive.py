"""T62 阶段 0（2026-12-10）：ai_chat_archive 消息冷表——N 月无活动会话整体
归档（scripts/archive_messages.py），热表只留近期、冷表按原 id 落（主键=原
ai_chat.id，天然防重复归档）；读路径 db.get_chats 热冷合并。

幂等纪律（docs/lessons.md #1）：建表前 inspect 守卫，任何中间态重启自愈。
content 直接用 MEDIUMTEXT（2026-12-11 排查修正）：与热表迁移 0026 口径一致
——TEXT 64KB 上限会击穿 >64KB 的归档消息（0026 同款事故在冷表重演），
归档 INSERT..SELECT 原样搬运、不能依赖热表列宽。"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMTEXT

revision = "0046_ai_chat_archive"
down_revision = "0045_agent_jobs"


def upgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "ai_chat_archive" not in insp.get_table_names():
        op.create_table(
            "ai_chat_archive",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
            sa.Column("session_id", sa.String(36), nullable=False, index=True),
            sa.Column("role", sa.String(20), nullable=False),
            sa.Column("content", MEDIUMTEXT, nullable=False),
            sa.Column("images", sa.Text, nullable=True),
            sa.Column("sender", sa.String(32), server_default=""),
            sa.Column("recipient", sa.String(32), server_default=""),
            sa.Column("turn", sa.Integer, server_default="0"),
            sa.Column("type", sa.String(16), server_default="chat"),
            sa.Column("aigc", sa.Integer, server_default="0"),
            sa.Column("msg_id", sa.String(36), nullable=True),
            sa.Column("create_time", sa.TIMESTAMP, server_default=sa.func.now()),
            sa.Column("archived_at", sa.TIMESTAMP, server_default=sa.func.now(),
                      index=True),
        )


def downgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "ai_chat_archive" in insp.get_table_names():
        op.drop_table("ai_chat_archive")
