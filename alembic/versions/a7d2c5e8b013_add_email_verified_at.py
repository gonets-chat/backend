"""Добавляет отметку о подтверждении почты."""

import sqlalchemy as sa

from alembic import op

revision = "a7d2c5e8b013"
down_revision = "f6c8d3e1a925"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "email_verified_at")
