"""Хранит личные посты, записи сообществ, комментарии, лайки и закладки."""

from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from dto.feed import FeedPost, PostCommentItem, PostCommunity, PostReaction
from dto.user import UserListItem
from enums import PostVisibility
from exc import PostNotFoundError
from infrastructure.base import BaseRepository
from infrastructure.models import (
    Post,
    PostBookmark,
    PostComment,
    PostLike,
    Public,
    PublicMember,
    User,
)


def visible_posts() -> tuple[ColumnElement[bool], ...]:
    return (
        Post.visibility == PostVisibility.PUBLIC,
        Post.is_deleted.is_(False),
        or_(
            Post.public_id.is_(None),
            select(Public.id)
            .where(
                Public.id == Post.public_id,
                Public.is_deleted.is_(False),
                Public.is_private.is_(False),
            )
            .correlate(Post)
            .exists(),
        ),
    )


class PostRepository(BaseRepository[Post]):
    model = Post

    async def feed(  # noqa: PLR0913
        self,
        user_id: UUID,
        before: UUID | None,
        limit: int,
        *,
        saved_only: bool,
        public_id: UUID | None = None,
        author_id: UUID | None = None,
    ) -> list[FeedPost]:
        liked = (
            select(PostLike.id)
            .where(PostLike.post_id == Post.id, PostLike.user_id == user_id)
            .exists()
        )
        likes = (
            select(func.count(PostLike.id))
            .where(PostLike.post_id == Post.id)
            .scalar_subquery()
        )
        saved = (
            select(PostBookmark.post_id)
            .where(
                PostBookmark.post_id == Post.id,
                PostBookmark.user_id == user_id,
                PostBookmark.saved.is_(True),
            )
            .exists()
        )
        comments = (
            select(func.count(PostComment.id))
            .where(PostComment.post_id == Post.id, PostComment.is_deleted.is_(False))
            .scalar_subquery()
        )
        query = (
            select(Post, User, Public, likes, liked, comments, saved)
            .join(User, User.id == Post.author_id)
            .outerjoin(Public, Public.id == Post.public_id)
            .where(*visible_posts())
            .order_by(Post.id.desc())
            .limit(limit)
        )
        if before is not None:
            query = query.where(Post.id < before)

        if saved_only:
            query = query.where(saved)
        elif public_id is not None:
            query = query.where(Post.public_id == public_id)
        elif author_id is not None:
            # A person's wall: their own posts, not the ones in communities.
            query = query.where(Post.author_id == author_id, Post.public_id.is_(None))
        else:
            subscribed = (
                select(PublicMember.id)
                .where(
                    PublicMember.public_id == Post.public_id,
                    PublicMember.user_id == user_id,
                )
                .exists()
            )
            query = query.where(
                or_(Post.public_id.is_(None), Public.owner_id == user_id, subscribed)
            )

        rows = await self.session.execute(query)
        return [
            FeedPost(
                id=post.id,
                content=post.content,
                created_at=post.created_at,
                author=UserListItem.model_validate(author),
                community=post_community(public) if public is not None else None,
                likes_count=count,
                liked=viewer_liked,
                comments_count=comment_count,
                saved=viewer_saved,
            )
            for (
                post,
                author,
                public,
                count,
                viewer_liked,
                comment_count,
                viewer_saved,
            ) in rows
        ]

    async def create(
        self, author_id: UUID, content: str, *, public_id: UUID | None = None
    ) -> Post:
        post = Post(author_id=author_id, content=content, public_id=public_id)
        return await self._create_with_object(post)

    async def set_like(
        self, post_id: UUID, user_id: UUID, *, liked: bool
    ) -> PostReaction | None:
        # Serialize changes to the post's stored counter within this transaction.
        post = await self.session.scalar(
            select(Post).where(Post.id == post_id, *visible_posts()).with_for_update()
        )
        if post is None:
            return None

        if liked:
            await self.session.execute(
                insert(PostLike)
                .values(post_id=post_id, user_id=user_id)
                .on_conflict_do_nothing(
                    index_elements=[PostLike.post_id, PostLike.user_id]
                )
            )
        else:
            await self.session.execute(
                delete(PostLike).where(
                    PostLike.post_id == post_id, PostLike.user_id == user_id
                )
            )

        count = await self.session.scalar(
            select(func.count(PostLike.id)).where(PostLike.post_id == post_id)
        )
        post.likes_count = count or 0
        return PostReaction(likes_count=post.likes_count, liked=liked)

    async def public_post(self, post_id: UUID, *, lock: bool = False) -> Post:
        query = select(Post).where(Post.id == post_id, *visible_posts())
        post = await self.session.scalar(query.with_for_update() if lock else query)
        if post is None:
            raise PostNotFoundError
        return post

    async def set_bookmark(
        self, post_id: UUID, user_id: UUID, *, saved: bool, legacy: bool = False
    ) -> bool:
        await self.public_post(post_id, lock=True)
        statement = insert(PostBookmark).values(
            post_id=post_id, user_id=user_id, saved=saved
        )
        key = [PostBookmark.user_id, PostBookmark.post_id]
        if legacy:
            # A previously cleared bookmark must not be restored by another browser.
            await self.session.execute(
                statement.on_conflict_do_nothing(index_elements=key)
            )
            return bool(
                await self.session.scalar(
                    select(PostBookmark.saved).where(
                        PostBookmark.user_id == user_id, PostBookmark.post_id == post_id
                    )
                )
            )
        await self.session.execute(
            statement.on_conflict_do_update(index_elements=key, set_={"saved": saved})
        )
        return saved

    async def comments(
        self, post_id: UUID, before: UUID | None, limit: int
    ) -> list[PostCommentItem]:
        query = (
            select(PostComment, User)
            .join(User, User.id == PostComment.author_id)
            .where(PostComment.post_id == post_id, PostComment.is_deleted.is_(False))
            .order_by(PostComment.id.desc())
            .limit(limit)
        )
        if before is not None:
            query = query.where(PostComment.id < before)
        return [
            comment_item(comment, UserListItem.model_validate(author))
            for comment, author in await self.session.execute(query)
        ]

    async def count_comments(self, post_id: UUID) -> int:
        return (
            await self.session.scalar(
                select(func.count(PostComment.id)).where(
                    PostComment.post_id == post_id, PostComment.is_deleted.is_(False)
                )
            )
            or 0
        )

    async def find_comment(self, post_id: UUID, comment_id: UUID) -> PostComment | None:
        return await self.session.scalar(
            select(PostComment).where(
                PostComment.id == comment_id, PostComment.post_id == post_id
            )
        )

    async def create_comment(
        self, post_id: UUID, author_id: UUID, content: str, client_id: UUID | None
    ) -> PostComment:
        if client_id is not None:
            existing = await self.session.scalar(
                select(PostComment).where(
                    PostComment.post_id == post_id,
                    PostComment.author_id == author_id,
                    PostComment.client_id == client_id,
                )
            )
            if existing is not None:
                return existing
        comment = PostComment(
            post_id=post_id, author_id=author_id, content=content, client_id=client_id
        )
        self.session.add(comment)
        await self.session.flush()
        return comment

    async def delete_comment(self, comment: PostComment) -> None:
        comment.is_deleted = True
        await self.session.flush()


def comment_item(comment: PostComment, author: UserListItem) -> PostCommentItem:
    return PostCommentItem(
        id=comment.id,
        content=comment.content,
        author=author,
        created_at=comment.created_at,
    )


def post_community(public: Public) -> PostCommunity:
    return PostCommunity(
        slug=public.slug, name=public.name, avatar_url=public.avatar_url
    )
