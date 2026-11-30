"""0042: 智能体通话记录 agent_calls（2026-11-30，T30 星型通话制 P0-1；
方案 plans/agent-relations-2026-11.md §5.2/§8）

- 每行一次统筹↔本地 agent 委派通话：状态机 working→done/failed/cancelled、
  goal/摘要/产物/阶段/进度/耗时——主对话通话卡（进度/时长/产物）与
  Agent View 任务列表的数据源。
- 时间列由应用侧 beijing_now() 显式写入（LLM 可见时间纪律），不用
  server_default func.now()（服务器时区是 UTC）。
幂等纪律：create_table 前 inspect 守卫（fresh 库 create_all 已建表则跳过）。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0042_agent_calls"
down_revision = "0041_plan_step_depends_on"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "agent_calls" in insp.get_table_names():
        return
    op.create_table(
        "agent_calls",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.String(32), nullable=False, index=True, server_default=""),
        sa.Column("user_id", sa.Integer, nullable=False, index=True),
        sa.Column("session_id", sa.String(36), nullable=False, index=True, server_default=""),
        sa.Column("request_id", sa.String(36), nullable=False, index=True, server_default=""),
        sa.Column("from_agent", sa.String(32), nullable=False, server_default="orchestrator"),
        sa.Column("to_agent", sa.String(32), nullable=False, index=True, server_default=""),
        sa.Column("goal", sa.String(500), nullable=False, server_default=""),
        sa.Column("envelope_json", sa.Text, nullable=True),
        sa.Column("status", sa.String(16), nullable=False, index=True, server_default="queued"),
        sa.Column("summary", sa.Text, nullable=True),
        sa.Column("artifacts_json", sa.Text, nullable=True),
        sa.Column("error", sa.String(500), nullable=False, server_default=""),
        sa.Column("phase", sa.String(32), nullable=False, server_default=""),
        sa.Column("progress", sa.Integer, nullable=False, server_default="0"),
        sa.Column("duration_seconds", sa.Integer, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP, nullable=True),
        sa.Column("started_at", sa.TIMESTAMP, nullable=True),
        sa.Column("finished_at", sa.TIMESTAMP, nullable=True),
    )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "agent_calls" in insp.get_table_names():
        op.drop_table("agent_calls")
