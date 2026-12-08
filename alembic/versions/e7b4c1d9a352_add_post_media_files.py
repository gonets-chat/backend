"""Добавляет байты картинок постов."""

import sqlalchemy as sa

from alembic import op

revision = "e7b4c1d9a352"
down_revision = "d5f2a9c3e718"


def upgrade() -> None:
    op.create_table(
        "post_media_files",
        sa.Column(
            "media_id",
            sa.Uuid(),
            sa.ForeignKey("post_media.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("content_type", sa.String(20), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("post_media_files")
