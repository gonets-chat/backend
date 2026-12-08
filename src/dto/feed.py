"""Описывает публикации, страницы ленты, комментарии и закладки."""

from datetime import datetime
from uuid import UUID

from pydantic import Field

from dto.base import DTOBase
from dto.user import UserListItem


class PostCreate(DTOBase):
    content: str = Field(min_length=1, max_length=4000)


class PostReaction(DTOBase):
    likes_count: int
    liked: bool


class PostCommunity(DTOBase):
    slug: str
    name: str
    avatar_url: str | None


class FeedPost(PostReaction):
    id: UUID
    content: str
    created_at: datetime
    author: UserListItem
    community: PostCommunity | None = None
    comments_count: int = 0
    saved: bool = False
    # Links to the post's pictures, in order: GET /posts/{post_id}/media/{media_id}.
    images: list[str] = Field(default_factory=list)
    # The viewer may delete it: their own post, or one in a community they own.
    can_delete: bool = False


class FeedPage(DTOBase):
    items: list[FeedPost]
    next_before: UUID | None = None
    viewer: UserListItem


class BookmarkState(DTOBase):
    saved: bool


class CommentCreate(DTOBase):
    content: str = Field(min_length=1, max_length=500)
    client_id: UUID | None = None


class PostCommentItem(DTOBase):
    id: UUID
    content: str
    created_at: datetime
    author: UserListItem


class CommentCount(DTOBase):
    comments_count: int


class CommentPage(CommentCount):
    items: list[PostCommentItem]
    next_before: UUID | None


class CommentCreated(CommentCount):
    item: PostCommentItem
