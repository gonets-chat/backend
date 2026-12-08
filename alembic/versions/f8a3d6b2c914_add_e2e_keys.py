"""Добавляет ключи сквозного шифрования и шифр сообщений."""

import sqlalchemy as sa

from alembic import op

revision = "f8a3d6b2c914"
down_revision = "e7b4c1d9a352"


def upgrade() -> None:
    op.create_table(
        "user_keys",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("public_key", sa.String(120), nullable=False),
        sa.Column("backup", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.add_column("messages", sa.Column("e2e", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "e2e")
    op.drop_table("user_keys")
