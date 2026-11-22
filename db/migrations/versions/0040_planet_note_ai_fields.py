"""0040: planet_notes AI 字段 + 复审徽章（2026-11-21，知识星球大融合 P2；
路线 docs/knowledge-planet-vision-2026-11.md §4）

- tags：AI 自动填充的标签（逗号分隔，人可改）
- verified / verified_at：人工「已验证」复审徽章（人确认内容正确后点亮）
- ai_fields_hash：上次 AI 字段生成时的正文哈希——源变检测（笔记内容改
  了 hash 不同 → 重新生成摘要/标签，订阅笔记内容 hash 语义）

幂等纪律：列已存在跳过。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0040_planet_note_ai_fields"
down_revision = "0039_user_subscriptions"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("planet_notes")}
    if "tags" not in cols:
        op.add_column("planet_notes", sa.Column(
            "tags", sa.String(200), nullable=False, server_default=text("''")))
    if "verified" not in cols:
        op.add_column("planet_notes", sa.Column(
            "verified", sa.Boolean, nullable=False, server_default=text("0")))
    if "verified_at" not in cols:
        op.add_column("planet_notes", sa.Column(
            "verified_at", sa.TIMESTAMP, nullable=True))
    if "ai_fields_hash" not in cols:
        op.add_column("planet_notes", sa.Column(
            "ai_fields_hash", sa.String(64), nullable=False, server_default=text("''")))


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("planet_notes")}
    for name in ("tags", "verified", "verified_at", "ai_fields_hash"):
        if name in cols:
            op.drop_column("planet_notes", name)
