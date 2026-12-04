"""Хранит содержимое вложений отдельно от истории сообщений."""

import sqlalchemy as sa

from alembic import op

revision = "a74c24edf38e"
down_revision = "d491e5ca827f"


def upgrade() -> None:
    op.create_table(
        "message_files",
        sa.Column(
            "message_id",
            sa.Uuid(),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("message_files")
