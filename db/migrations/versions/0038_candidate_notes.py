"""0038: candidate_notes 对话沉淀候选区（T6-P1，2026-11-20 设计定稿）
设计见 plans/planet-candidates-2026-11.md；AI 写回提案制——候选独立存储
不污染正文，人确认后晋升星球笔记；只归档不删除。幂等纪律：已存在跳过。"""

from alembic import op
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
        op.Column("id", op.Integer, primary_key=True, autoincrement=True),
        op.Column("user_id", op.Integer, nullable=False, index=True),
        op.Column("session_id", op.String(36), nullable=False, index=True, server_default=""),
        op.Column("title", op.String(200), nullable=False, server_default=""),
        op.Column("summary", op.Text, nullable=False),
        op.Column("source_refs", op.Text, nullable=False),
        op.Column("suggest_planet", op.String(100), nullable=False, server_default=""),
        op.Column("suggest_map", op.String(100), nullable=False, server_default=""),
        op.Column("status", op.String(16), nullable=False, index=True, server_default="pending"),
        op.Column("accepted_planet_id", op.Integer, nullable=True),
        op.Column("accepted_note_id", op.Integer, nullable=True),
        op.Column("create_time", op.TIMESTAMP, nullable=False,
                  server_default=text("CURRENT_TIMESTAMP")),
    )


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "candidate_notes" in insp.get_table_names():
        op.drop_table("candidate_notes")
