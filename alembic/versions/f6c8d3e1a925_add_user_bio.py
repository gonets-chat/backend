"""Добавляет поле «о себе» в профиль."""

import sqlalchemy as sa

from alembic import op

revision = "f6c8d3e1a925"
down_revision = "e5b7c2d9f014"


def upgrade() -> None:
    op.add_column("users", sa.Column("bio", sa.String(length=300), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "bio")
