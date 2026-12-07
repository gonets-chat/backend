"""Модерация: статистика, блокировка людей, скрытие постов и сообществ."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from dto.admin import (
    AdminAuthor,
    AdminComment,
    AdminCommunity,
    AdminCommunityUpdate,
    AdminPage,
    AdminPost,
    AdminPostCommunity,
    AdminStats,
    AdminUser,
    AdminUserUpdate,
)
from exc import (
    AdminRequiredError,
    AdminSelfActionError,
    CommunityNotFoundError,
    PostCommentNotFoundError,
    PostNotFoundError,
)
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import Post, PostComment, Public, User
from infrastructure.repositories.admin import AdminRepository
from infrastructure.repositories.post import PostRepository
from infrastructure.repositories.user_session import UserSessionRepository


def _author(user: User) -> AdminAuthor:
    return AdminAuthor.model_validate(user)


def _post(post: Post, author: User, public: Public | None) -> AdminPost:
    return AdminPost(
        id=post.id,
        title=post.title,
        content=post.content,
        author=_author(author),
        community=(
            AdminPostCommunity(slug=public.slug, name=public.name) if public else None
        ),
        created_at=post.created_at,
        likes_count=post.likes_count,
        comments_count=post.comments_count,
        is_deleted=post.is_deleted,
    )


def _comment(comment: PostComment, author: User) -> AdminComment:
    return AdminComment(
        id=comment.id,
        post_id=comment.post_id,
        content=comment.content,
        author=_author(author),
        created_at=comment.created_at,
        is_deleted=comment.is_deleted,
    )


def _community(public: Public, owner: User) -> AdminCommunity:
    return AdminCommunity(
        id=public.id,
        slug=public.slug,
        name=public.name,
        category=public.category,
        owner=_author(owner),
        members_count=public.members_count,
        posts_count=public.posts_count,
        is_verified=public.is_verified,
        is_private=public.is_private,
        is_deleted=public.is_deleted,
        created_at=public.created_at,
    )


@dataclass(slots=True)
class AdminService:
    admin: AdminRepository
    posts: PostRepository
    sessions: UserSessionRepository

    async def require_admin(self, user_id: UUID) -> None:
        user = await self.admin.user(user_id)
        if user is None or not user.is_admin or user.banned_at is not None:
            raise AdminRequiredError(user_id)

    async def stats(self, online: int) -> AdminStats:
        now = datetime.now(UTC)
        day, week = now - timedelta(days=1), now - timedelta(days=7)
        return AdminStats(
            users_total=await self.admin.count_users(),
            users_new_day=await self.admin.count_users(since=day),
            users_new_week=await self.admin.count_users(since=week),
            users_banned=await self.admin.count_banned(),
            users_online=online,
            posts_total=await self.admin.count_posts(),
            posts_new_day=await self.admin.count_posts(since=day),
            comments_total=await self.admin.count_comments(),
            messages_total=await self.admin.count_messages(),
            messages_new_day=await self.admin.count_messages(since=day),
            communities_total=await self.admin.count_communities(),
        )

    async def users(
        self, search: str | None, offset: int, limit: int
    ) -> AdminPage[AdminUser]:
        users, total = await self.admin.users(search, offset, limit)
        return AdminPage(
            items=[AdminUser.model_validate(user) for user in users], total=total
        )

    async def update_user(
        self, actor_id: UUID, user_id: UUID, change: AdminUserUpdate
    ) -> tuple[AdminUser, bool]:
        """Возвращает человека и признак того, что его сессии надо закрыть."""
        user = await self.admin.user(user_id, lock=True)
        if user is None:
            raise UserNotFoundError(user_id=user_id)
        if user_id == actor_id and (change.banned or change.is_admin is False):
            raise AdminSelfActionError
        just_banned = False
        if change.banned is not None:
            if change.banned and user.banned_at is None:
                user.banned_at = datetime.now(UTC)
                just_banned = True
            elif not change.banned:
                user.banned_at = None
        if change.is_admin is not None:
            user.is_admin = change.is_admin
        if change.is_test is not None:
            user.is_test = change.is_test
        await self.admin.flush()
        if just_banned:
            await self.sessions.revoke_others(user.id, None)
        return AdminUser.model_validate(user), just_banned

    async def posts_page(
        self, search: str | None, offset: int, limit: int, *, deleted: bool | None
    ) -> AdminPage[AdminPost]:
        rows, total = await self.admin.posts(search, offset, limit, deleted=deleted)
        return AdminPage(items=[_post(*row) for row in rows], total=total)

    async def set_post_deleted(self, post_id: UUID, *, deleted: bool) -> AdminPost:
        row = await self.admin.post(post_id)
        if row is None:
            raise PostNotFoundError
        row[0].is_deleted = deleted
        await self.admin.flush()
        return _post(*row)

    async def comments_page(
        self, search: str | None, offset: int, limit: int, *, deleted: bool | None
    ) -> AdminPage[AdminComment]:
        rows, total = await self.admin.comments(search, offset, limit, deleted=deleted)
        return AdminPage(items=[_comment(*row) for row in rows], total=total)

    async def set_comment_deleted(
        self, comment_id: UUID, *, deleted: bool
    ) -> AdminComment:
        row = await self.admin.comment(comment_id)
        if row is None:
            raise PostCommentNotFoundError
        comment = row[0]
        post = await self.admin.lock_post(comment.post_id)
        comment.is_deleted = deleted
        await self.admin.flush()
        if post is not None:
            post.comments_count = await self.posts.count_comments(post.id)
            await self.admin.flush()
        return _comment(*row)

    async def communities_page(
        self, search: str | None, offset: int, limit: int
    ) -> AdminPage[AdminCommunity]:
        rows, total = await self.admin.communities(search, offset, limit)
        return AdminPage(items=[_community(*row) for row in rows], total=total)

    async def update_community(
        self, public_id: UUID, change: AdminCommunityUpdate
    ) -> AdminCommunity:
        row = await self.admin.community(public_id)
        if row is None:
            raise CommunityNotFoundError
        public = row[0]
        if change.is_deleted is not None:
            public.is_deleted = change.is_deleted
        if change.is_verified is not None:
            public.is_verified = change.is_verified
        await self.admin.flush()
        return _community(*row)
