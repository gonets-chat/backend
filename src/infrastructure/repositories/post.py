"""Хранит личные посты, записи сообществ, комментарии, лайки и закладки."""

from collections.abc import Sequence
from uuid import UUID, uuid7

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from dto.feed import FeedPost, PostCommentItem, PostCommunity, PostReaction
from dto.user import UserListItem
from enums import MediaType, PostVisibility
from exc import PostNotFoundError
from infrastructure.base import BaseRepository
from infrastructure.models import (
    Post,
    PostBookmark,
    PostComment,
    PostLike,
    PostMedia,
    PostMediaFile,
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

        rows = list(await self.session.execute(query))
        images = await self.images([post.id for post, *_ in rows])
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
                images=images.get(post.id, []),
                can_delete=post.author_id == user_id
                or (public is not None and public.owner_id == user_id),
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
        self,
        author_id: UUID,
        content: str,
        *,
        public_id: UUID | None = None,
        images: Sequence[tuple[str, bytes]] = (),
    ) -> Post:
        """A post with its pictures, in the order given: (content type, bytes) each."""
        post = await self._create_with_object(
            Post(author_id=author_id, content=content, public_id=public_id)
        )
        for position, (content_type, data) in enumerate(images):
            media_id = uuid7()
            self.session.add(
                PostMedia(
                    id=media_id,
                    post_id=post.id,
                    media_type=MediaType.IMAGE,
                    url=f"/posts/{post.id}/media/{media_id}",
                    position=position,
                )
            )
            self.session.add(
                PostMediaFile(
                    media_id=media_id, content_type=content_type, content=data
                )
            )
        if images:
            await self.session.flush()
        return post

    async def images(self, post_ids: Sequence[UUID]) -> dict[UUID, list[str]]:
        """The links to each post's pictures, in order."""
        if not post_ids:
            return {}
        rows = await self.session.execute(
            select(PostMedia.post_id, PostMedia.url)
            .where(
                PostMedia.post_id.in_(post_ids),
                PostMedia.media_type == MediaType.IMAGE,
            )
            .order_by(PostMedia.post_id, PostMedia.position)
        )
        found: dict[UUID, list[str]] = {}
        for post_id, url in rows:
            found.setdefault(post_id, []).append(url)
        return found

    async def media_file(self, post_id: UUID, media_id: UUID) -> PostMediaFile | None:
        """A visible post's picture; None for a hidden post or a wrong pair."""
        return await self.session.scalar(
            select(PostMediaFile)
            .join(PostMedia, PostMedia.id == PostMediaFile.media_id)
            .join(Post, Post.id == PostMedia.post_id)
            .where(
                PostMediaFile.media_id == media_id,
                PostMedia.post_id == post_id,
                *visible_posts(),
            )
        )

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

    async def community_owner(self, public_id: UUID) -> UUID | None:
        return await self.session.scalar(
            select(Public.owner_id).where(Public.id == public_id)
        )

    async def delete_post(self, post: Post) -> None:
        """Hides the post; a community's post count goes down with it."""
        post.is_deleted = True
        if post.public_id is not None:
            await self.session.execute(
                update(Public)
                .where(Public.id == post.public_id, Public.posts_count > 0)
                .values(posts_count=Public.posts_count - 1)
            )
        await self.session.flush()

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
