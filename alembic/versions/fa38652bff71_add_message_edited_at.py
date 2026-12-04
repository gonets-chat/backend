"""Хранит время правки текста отдельно от прочтения сообщений."""

import sqlalchemy as sa

from alembic import op

revision = "fa38652bff71"
down_revision = "e39d71152b72"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("edited_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("messages", "edited_at")
