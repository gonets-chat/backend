"""Добавляет ответы на сообщения и пометку «переслано от»."""

import sqlalchemy as sa

from alembic import op

revision = "d4a9b6c1e832"
down_revision = "c8e2f4a6b701"


def upgrade() -> None:
    op.add_column("messages", sa.Column("reply", sa.JSON(), nullable=True))
    op.add_column(
        "messages", sa.Column("forwarded_from", sa.String(length=120), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("messages", "forwarded_from")
    op.drop_column("messages", "reply")
