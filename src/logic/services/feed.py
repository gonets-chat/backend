"""Публикует записи и обслуживает ленту, реакции, комментарии и закладки."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from dto.feed import (
    BookmarkState,
    CommentCount,
    CommentCreate,
    CommentCreated,
    CommentPage,
    FeedPage,
    FeedPost,
    PostReaction,
)
from dto.user import UserListItem
from exc import (
    EmptyPostError,
    PostCommentNotFoundError,
    PostCommentPermissionError,
    PostNotFoundError,
    PostPermissionError,
)
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import Public
from infrastructure.repositories.post import (
    PostRepository,
    comment_item,
    post_community,
)
from infrastructure.repositories.user import UserRepository


@dataclass(slots=True)
class FeedService:
    posts: PostRepository
    users: UserRepository

    async def viewer(self, user_id: UUID) -> UserListItem:
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return UserListItem.model_validate(user)

    async def read(  # noqa: PLR0913
        self,
        user_id: UUID,
        before: UUID | None,
        limit: int,
        *,
        saved_only: bool = False,
        public_id: UUID | None = None,
        author_id: UUID | None = None,
    ) -> FeedPage:
        viewer = await self.viewer(user_id)
        if author_id is not None and await self.users.get_by_id(author_id) is None:
            raise UserNotFoundError(author_id)
        posts = await self.posts.feed(
            user_id,
            before,
            limit + 1,
            saved_only=saved_only,
            public_id=public_id,
            author_id=author_id,
        )
        return FeedPage(
            viewer=viewer,
            items=posts[:limit],
            next_before=posts[limit - 1].id if len(posts) > limit else None,
        )

    async def publish(
        self,
        user_id: UUID,
        content: str,
        *,
        public: Public | None = None,
        images: Sequence[tuple[str, bytes]] = (),
    ) -> FeedPost:
        """A post of text, pictures or both; at least one of them."""
        if not content.strip() and not images:
            raise EmptyPostError
        viewer = await self.viewer(user_id)
        post = await self.posts.create(
            user_id,
            content,
            public_id=public.id if public else None,
            images=images,
        )
        links = await self.posts.images([post.id]) if images else {}
        return FeedPost(
            id=post.id,
            content=post.content,
            created_at=post.created_at,
            author=viewer,
            community=post_community(public) if public else None,
            likes_count=0,
            liked=False,
            images=links.get(post.id, []),
            can_delete=True,
        )

    async def media(self, post_id: UUID, media_id: UUID) -> tuple[str, bytes]:
        file = await self.posts.media_file(post_id, media_id)
        if file is None:
            raise PostNotFoundError
        return file.content_type, file.content

    async def react(self, post_id: UUID, user_id: UUID, *, liked: bool) -> PostReaction:
        reaction = await self.posts.set_like(post_id, user_id, liked=liked)
        if reaction is None:
            raise PostNotFoundError
        return reaction

    async def bookmark(
        self, post_id: UUID, user_id: UUID, *, saved: bool, legacy: bool = False
    ) -> BookmarkState:
        return BookmarkState(
            saved=await self.posts.set_bookmark(
                post_id, user_id, saved=saved, legacy=legacy
            )
        )

    async def delete_post(self, post_id: UUID, user_id: UUID) -> None:
        """The author removes their post; a community's owner, any post in it."""
        post = await self.posts.public_post(post_id, lock=True)
        if post.author_id != user_id and (
            post.public_id is None
            or await self.posts.community_owner(post.public_id) != user_id
        ):
            raise PostPermissionError(user_id)
        await self.posts.delete_post(post)

    async def read_comments(
        self, post_id: UUID, before: UUID | None, limit: int
    ) -> CommentPage:
        await self.posts.public_post(post_id)
        comments = await self.posts.comments(post_id, before, limit + 1)
        return CommentPage(
            items=comments[:limit],
            next_before=comments[limit - 1].id if len(comments) > limit else None,
            comments_count=await self.posts.count_comments(post_id),
        )

    async def add_comment(
        self, post_id: UUID, user_id: UUID, obj: CommentCreate
    ) -> CommentCreated:
        author = await self.viewer(user_id)
        post = await self.posts.public_post(post_id, lock=True)
        comment = await self.posts.create_comment(
            post_id, user_id, obj.content, obj.client_id
        )
        if comment.is_deleted:
            raise PostCommentNotFoundError
        post.comments_count = await self.posts.count_comments(post_id)
        return CommentCreated(
            item=comment_item(comment, author), comments_count=post.comments_count
        )

    async def delete_comment(
        self, post_id: UUID, comment_id: UUID, user_id: UUID
    ) -> CommentCount:
        post = await self.posts.public_post(post_id, lock=True)
        comment = await self.posts.find_comment(post_id, comment_id)
        if comment is None:
            raise PostCommentNotFoundError
        if comment.author_id != user_id:
            raise PostCommentPermissionError(user_id)
        await self.posts.delete_comment(comment)
        post.comments_count = await self.posts.count_comments(post_id)
        return CommentCount(comments_count=post.comments_count)
