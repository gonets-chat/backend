"""Хранит картинки аватаров отдельно от пользователей."""

import sqlalchemy as sa

from alembic import op

revision = "b3d7a1c94e55"
down_revision = "a74c24edf38e"


def upgrade() -> None:
    op.create_table(
        "user_avatars",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("media_type", sa.String(length=20), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("user_avatars")
