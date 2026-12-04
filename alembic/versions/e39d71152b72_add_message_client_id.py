"""Добавляет идентификатор клиента для безопасного повтора отправки."""

import sqlalchemy as sa
from alembic import op

revision = "e39d71152b72"
down_revision = "5c1f3a7d9e20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint(
        "uq_message_client_id", "messages", ["chat_id", "sender_id", "client_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_message_client_id", "messages", type_="unique")
    op.drop_column("messages", "client_id")
