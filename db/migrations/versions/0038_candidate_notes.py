"""0038: candidate_notes 对话沉淀候选区（T6-P1，2026-11-20 设计定稿）
设计见 plans/planet-candidates-2026-11.md；AI 写回提案制——候选独立存储
不污染正文，人确认后晋升星球笔记；只归档不删除。幂等纪律：已存在跳过。"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0038_candidate_notes"
down_revision = "0037_script_calls"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "candidate_notes" in insp.get_table_names():
        return
    op.create_table(
        "candidate_notes",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer, nullable=False, index=True),
        sa.Column("session_id", sa.String(36), nullable=False, index=True, server_default=""),
        sa.Column("title", sa.String(200), nullable=False, server_default=""),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("source_refs", sa.Text, nullable=False),
        sa.Column("suggest_planet", sa.String(100), nullable=False, server_default=""),
        sa.Column("suggest_map", sa.String(100), nullable=False, server_default=""),
        sa.Column("status", sa.String(16), nullable=False, index=True, server_default="pending"),
        sa.Column("accepted_planet_id", sa.Integer, nullable=True),
        sa.Column("accepted_note_id", sa.Integer, nullable=True),
        sa.Column("create_time", sa.TIMESTAMP, nullable=False,
                  server_default=text("CURRENT_TIMESTAMP")),
    )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "candidate_notes" in insp.get_table_names():
        op.drop_table("candidate_notes")
