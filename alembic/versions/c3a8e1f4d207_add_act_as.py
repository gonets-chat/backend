"""Добавляет тестовые аккаунты, сессии act-as и журнал их выдачи."""

import sqlalchemy as sa

from alembic import op

revision = "c3a8e1f4d207"
down_revision = "b9e4d2a7c160"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_test", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "user_sessions",
        sa.Column("act_as", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "act_as_grants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_act_as_grants_user_id", "act_as_grants", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_act_as_grants_user_id", table_name="act_as_grants")
    op.drop_table("act_as_grants")
    op.drop_column("user_sessions", "act_as")
    op.drop_column("users", "is_test")
