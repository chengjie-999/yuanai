"""T56 项目工作台（2026-12-09）：projects 表（云端项目注册表）+
chat_session.project_id（会话按项目归属，可空=无项目/旧数据）

幂等纪律（docs/lessons.md #1）：表/列全部 inspect 守卫，任何中间态重启自愈。"""

from alembic import op
import sqlalchemy as sa

revision = "0044_projects_table"
down_revision = "0043_moderation_columns"


def upgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "projects" not in insp.get_table_names():
        op.create_table(
            "projects",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer, nullable=False, index=True),
            sa.Column("name", sa.String(64), nullable=False),
            # Text 无 server_default（MySQL TEXT 不支持字面默认值，与模型 create_all 同口径）
            sa.Column("description", sa.Text, nullable=False),
            sa.Column("status", sa.String(16), nullable=False, server_default="active"),
            sa.Column("create_time", sa.TIMESTAMP, server_default=sa.func.now()),
            sa.Column("update_time", sa.TIMESTAMP, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "name", name="uq_projects_user_name"),
        )
    if "chat_session" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("chat_session")}
        if "project_id" not in cols:
            op.add_column("chat_session",
                          sa.Column("project_id", sa.Integer, nullable=True, index=True))


def downgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "chat_session" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("chat_session")}
        if "project_id" in cols:
            op.drop_column("chat_session", "project_id")
    if "projects" in insp.get_table_names():
        op.drop_table("projects")
