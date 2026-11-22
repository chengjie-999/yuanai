"""0041: 计划步骤依赖声明（2026-11-22，T25 ① 并行执行；
方案 plans/subagent-delegation-2026-11.md §三）

- depends_on：JSON 数组字符串（依赖步骤的 step_no 列表，如 "[1,2]"）
- 语义：显式 "[]"=无依赖可并行；NULL/空串=隐式依赖上一步（存量兼容——
  旧计划步骤按序创建、步骤 N 消费步骤 N-1 产物，不得默认并行）
幂等纪律：列已存在跳过。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0041_plan_step_depends_on"
down_revision = "0040_planet_note_ai_fields"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("plan_steps")}
    if "depends_on" not in cols:
        op.add_column("plan_steps", sa.Column(
            "depends_on", sa.Text, nullable=True))


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    cols = {c["name"] for c in insp.get_columns("plan_steps")}
    if "depends_on" in cols:
        op.drop_column("plan_steps", "depends_on")
