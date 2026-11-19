"""0036: 登录审计与失败计数窗口化（2026-11-19 用户「登录被冻结」排查驱动）

两个改动（幂等纪律：列/表已存在跳过）：
1. users.failed_login_at（TIMESTAMP 可空）——失败计数窗口化锚点：15 分钟外
   的旧失败重新起算，根治「几天前的失误累计触发锁定」（此前代码注释写
   「连续 5 次」实际是「累计 5 次」）
2. login_attempts 登录审计表——每次登录尝试落一行（结果/原因/IP/UA），
   后台「登录监控」可见：谁在什么时间用什么 IP 打哪个账号、锁定/冻结
   何时触发（此前日志只在服务器文件里，后台无任何异常可见性）
"""

from alembic import op
from sqlalchemy import inspect, text

revision = "0036_login_attempt_audit"
down_revision = "0035_unique_session_msg_id"


def upgrade():
    bind = op.get_bind()
    insp = inspect(bind)

    # 1. users.failed_login_at
    cols = {c["name"] for c in insp.get_columns("users")}
    if "failed_login_at" not in cols:
        op.execute(text(
            "ALTER TABLE users ADD COLUMN failed_login_at TIMESTAMP NULL"))

    # 2. login_attempts
    if "login_attempts" not in insp.get_table_names():
        op.create_table(
            "login_attempts",
            op.Column("id", op.Integer, primary_key=True, autoincrement=True),
            op.Column("username", op.String(50), nullable=False, index=True),
            op.Column("ip", op.String(64), nullable=False, server_default=""),
            op.Column("ua", op.String(200), nullable=False, server_default=""),
            op.Column("result", op.String(20), nullable=False, server_default=""),
            op.Column("reason", op.String(300), nullable=False, server_default=""),
            op.Column("create_time", op.TIMESTAMP, nullable=False,
                      server_default=text("CURRENT_TIMESTAMP"), index=True),
        )
        op.create_index("ix_login_attempts_user_time",
                        "login_attempts", ["username", "create_time"])


def downgrade():
    bind = op.get_bind()
    insp = inspect(bind)
    if "login_attempts" in insp.get_table_names():
        op.drop_table("login_attempts")
    cols = {c["name"] for c in insp.get_columns("users")}
    if "failed_login_at" in cols:
        op.execute(text("ALTER TABLE users DROP COLUMN failed_login_at"))
