"""Добавляет картинки сообществ."""

import sqlalchemy as sa

from alembic import op

revision = "d5f2a9c3e718"
down_revision = "c3a8e1f4d207"


def upgrade() -> None:
    op.create_table(
        "public_avatars",
        sa.Column(
            "public_id",
            sa.Uuid(),
            sa.ForeignKey("publics.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("media_type", sa.String(20), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("public_avatars")
