"""Добавляет закладки и ключи повторной отправки комментариев."""

import sqlalchemy as sa

from alembic import op

revision = "d491e5ca827f"
down_revision = "fa38652bff71"


def upgrade() -> None:
    op.create_table(
        "post_bookmarks",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "post_id",
            sa.Uuid(),
            sa.ForeignKey("posts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("saved", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_post_bookmarks_post_id", "post_bookmarks", ["post_id"])
    op.add_column("post_comments", sa.Column("client_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint(
        "uq_post_comment_client", "post_comments", ["post_id", "author_id", "client_id"]
    )
    op.create_index("ix_post_comments_post_id_id", "post_comments", ["post_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_post_comments_post_id_id", table_name="post_comments")
    op.drop_constraint("uq_post_comment_client", "post_comments", type_="unique")
    op.drop_column("post_comments", "client_id")
    op.drop_index("ix_post_bookmarks_post_id", table_name="post_bookmarks")
    op.drop_table("post_bookmarks")
