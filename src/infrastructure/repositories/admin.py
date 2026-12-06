"""Запросы админ-панели: счётчики и списки без фильтров видимости."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Select, false, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.models import Message, Post, PostComment, Public, User


def _like(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class AdminRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _count(self, model: type, *where: ColumnElement[bool]) -> int:
        query = select(func.count()).select_from(model).where(*where)
        return int(await self.session.scalar(query) or 0)

    async def count_users(self, *, since: datetime | None = None) -> int:
        return await self._count(User, User.created_at >= since if since else true())

    async def count_banned(self) -> int:
        return await self._count(User, User.banned_at.is_not(None))

    async def count_posts(self, *, since: datetime | None = None) -> int:
        return await self._count(
            Post,
            Post.is_deleted.is_(False),
            Post.created_at >= since if since else true(),
        )

    async def count_comments(self) -> int:
        return await self._count(PostComment, PostComment.is_deleted.is_(False))

    async def count_messages(self, *, since: datetime | None = None) -> int:
        return await self._count(
            Message, Message.created_at >= since if since else true()
        )

    async def count_communities(self) -> int:
        return await self._count(Public, Public.is_deleted.is_(False))

    async def _page[Row](
        self, query: Select[tuple[Row]], offset: int, limit: int
    ) -> tuple[list[Row], int]:
        total = await self.session.scalar(
            select(func.count()).select_from(query.order_by(None).subquery())
        )
        rows = await self.session.execute(query.offset(offset).limit(limit))
        return list(rows.all()), int(total or 0)

    async def users(
        self, search: str | None, offset: int, limit: int
    ) -> tuple[list[User], int]:
        query = select(User).order_by(User.created_at.desc(), User.id.desc())
        if search:
            pattern = _like(search)
            query = query.where(
                or_(
                    User.username.ilike(pattern),
                    User.email.ilike(pattern),
                    User.first_name.ilike(pattern),
                    User.second_name.ilike(pattern),
                )
            )
        rows, total = await self._page(query, offset, limit)
        return [row[0] for row in rows], total

    async def posts(
        self, search: str | None, offset: int, limit: int, *, deleted: bool | None
    ) -> tuple[list[tuple[Post, User, Public | None]], int]:
        query = (
            select(Post, User, Public)
            .join(User, User.id == Post.author_id)
            .outerjoin(Public, Public.id == Post.public_id)
            .order_by(Post.created_at.desc(), Post.id.desc())
        )
        if search:
            pattern = _like(search)
            query = query.where(
                or_(
                    Post.content.ilike(pattern),
                    Post.title.ilike(pattern),
                    User.username.ilike(pattern),
                )
            )
        if deleted is not None:
            query = query.where(Post.is_deleted.is_(true() if deleted else false()))
        rows, total = await self._page(query, offset, limit)
        return [(row[0], row[1], row[2]) for row in rows], total

    async def comments(
        self, search: str | None, offset: int, limit: int, *, deleted: bool | None
    ) -> tuple[list[tuple[PostComment, User]], int]:
        query = (
            select(PostComment, User)
            .join(User, User.id == PostComment.author_id)
            .order_by(PostComment.created_at.desc(), PostComment.id.desc())
        )
        if search:
            pattern = _like(search)
            query = query.where(
                or_(PostComment.content.ilike(pattern), User.username.ilike(pattern))
            )
        if deleted is not None:
            query = query.where(
                PostComment.is_deleted.is_(true() if deleted else false())
            )
        rows, total = await self._page(query, offset, limit)
        return [(row[0], row[1]) for row in rows], total

    async def communities(
        self, search: str | None, offset: int, limit: int
    ) -> tuple[list[tuple[Public, User]], int]:
        query = (
            select(Public, User)
            .join(User, User.id == Public.owner_id)
            .order_by(Public.members_count.desc(), Public.id)
        )
        if search:
            pattern = _like(search)
            query = query.where(
                or_(Public.name.ilike(pattern), Public.slug.ilike(pattern))
            )
        rows, total = await self._page(query, offset, limit)
        return [(row[0], row[1]) for row in rows], total

    async def user(self, user_id: UUID, *, lock: bool = False) -> User | None:
        query = select(User).where(User.id == user_id)
        return await self.session.scalar(query.with_for_update() if lock else query)

    async def post(self, post_id: UUID) -> tuple[Post, User, Public | None] | None:
        row = (
            await self.session.execute(
                select(Post, User, Public)
                .join(User, User.id == Post.author_id)
                .outerjoin(Public, Public.id == Post.public_id)
                .where(Post.id == post_id)
                .with_for_update(of=Post)
            )
        ).first()
        return (row[0], row[1], row[2]) if row else None

    async def comment(self, comment_id: UUID) -> tuple[PostComment, User] | None:
        row = (
            await self.session.execute(
                select(PostComment, User)
                .join(User, User.id == PostComment.author_id)
                .where(PostComment.id == comment_id)
                .with_for_update(of=PostComment)
            )
        ).first()
        return (row[0], row[1]) if row else None

    async def lock_post(self, post_id: UUID) -> Post | None:
        return await self.session.scalar(
            select(Post).where(Post.id == post_id).with_for_update()
        )

    async def community(self, public_id: UUID) -> tuple[Public, User] | None:
        row = (
            await self.session.execute(
                select(Public, User)
                .join(User, User.id == Public.owner_id)
                .where(Public.id == public_id)
                .with_for_update(of=Public)
            )
        ).first()
        return (row[0], row[1]) if row else None

    async def flush(self) -> None:
        await self.session.flush()
