"""T61 云边连接 v2（2026-12-10）：agent_jobs 作业队列 + agent_job_events 流式事件
+ agent_devices 设备码配对三列（pair_code/pair_expires/pair_failed）

幂等纪律（docs/lessons.md #1）：表/列全部 inspect 守卫，任何中间态重启自愈。"""

from alembic import op
import sqlalchemy as sa

revision = "0045_agent_jobs"
down_revision = "0044_projects_table"


def upgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "agent_jobs" not in insp.get_table_names():
        op.create_table(
            "agent_jobs",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("device_id", sa.Integer, nullable=False, index=True),
            sa.Column("kind", sa.String(32), nullable=False),
            sa.Column("payload", sa.Text, nullable=False),
            sa.Column("request_id", sa.String(64), nullable=False, server_default="",
                      index=True),
            sa.Column("status", sa.String(16), nullable=False, server_default="queued",
                      index=True),
            sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
            sa.Column("result", sa.Text, nullable=False),
            sa.Column("error", sa.String(500), nullable=False, server_default=""),
            sa.Column("create_time", sa.TIMESTAMP, server_default=sa.func.now()),
            sa.Column("taken_at", sa.TIMESTAMP, nullable=True),
            sa.Column("finish_time", sa.TIMESTAMP, nullable=True),
        )
    if "agent_job_events" not in insp.get_table_names():
        op.create_table(
            "agent_job_events",
            sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
            sa.Column("job_id", sa.Integer, nullable=False, index=True),
            sa.Column("seq", sa.Integer, nullable=False, server_default="0"),
            sa.Column("data", sa.Text, nullable=False),
            sa.Column("create_time", sa.TIMESTAMP, server_default=sa.func.now()),
        )
    if "agent_devices" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("agent_devices")}
        if "pair_code" not in cols:
            op.add_column("agent_devices",
                          sa.Column("pair_code", sa.String(12), nullable=False,
                                    server_default=""))
        if "pair_expires" not in cols:
            op.add_column("agent_devices",
                          sa.Column("pair_expires", sa.TIMESTAMP, nullable=True))
        if "pair_failed" not in cols:
            op.add_column("agent_devices",
                          sa.Column("pair_failed", sa.Integer, nullable=False,
                                    server_default="0"))


def downgrade():
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "agent_devices" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("agent_devices")}
        for name in ("pair_failed", "pair_expires", "pair_code"):
            if name in cols:
                op.drop_column("agent_devices", name)
    if "agent_job_events" in insp.get_table_names():
        op.drop_table("agent_job_events")
    if "agent_jobs" in insp.get_table_names():
        op.drop_table("agent_jobs")
