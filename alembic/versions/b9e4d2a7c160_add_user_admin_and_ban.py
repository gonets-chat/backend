"""Добавляет пользователям флаг админа и отметку о блокировке."""

import sqlalchemy as sa

from alembic import op

revision = "b9e4d2a7c160"
down_revision = "a7d2c5e8b013"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "users",
        sa.Column("banned_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "banned_at")
    op.drop_column("users", "is_admin")
