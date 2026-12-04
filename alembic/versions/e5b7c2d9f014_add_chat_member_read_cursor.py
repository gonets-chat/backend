"""Запоминает, до какого сообщения участник группы прочитал чат."""

import sqlalchemy as sa

from alembic import op

revision = "e5b7c2d9f014"
down_revision = "d4a9b6c1e832"


def upgrade() -> None:
    op.add_column("chat_members", sa.Column("last_read_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_members", "last_read_id")
