"""Запоминает, когда пользователь был в сети в последний раз."""

import sqlalchemy as sa

from alembic import op

revision = "c8e2f4a6b701"
down_revision = "b3d7a1c94e55"


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("users", "last_seen_at")
