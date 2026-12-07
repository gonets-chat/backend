"""Управляет публичными сообществами и их подписчиками."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from enums import PublicRole
from exc import CommunityNotFoundError
from infrastructure.base import BaseRepository
from infrastructure.models import Public, PublicAvatar, PublicMember, User
from infrastructure.repositories.relations import friend_peer_ids


class CommunityRepository(BaseRepository[Public]):
    model = Public

    async def public_by_slug(self, slug: str, *, lock: bool = False) -> Public:
        query = select(Public).where(
            Public.slug == slug,
            Public.is_private.is_(False),
            Public.is_deleted.is_(False),
        )
        public = await self.session.scalar(query.with_for_update() if lock else query)
        if public is None:
            raise CommunityNotFoundError
        return public

    async def public_list(self) -> list[Public]:
        result = await self.session.scalars(
            select(Public)
            .where(Public.is_private.is_(False), Public.is_deleted.is_(False))
            .order_by(Public.members_count.desc(), Public.id)
        )
        return list(result)

    async def subscribed_ids(self, viewer: UUID) -> set[UUID]:
        result = await self.session.scalars(
            select(PublicMember.public_id).where(PublicMember.user_id == viewer)
        )
        return set(result)

    async def members(
        self, public_id: UUID, limit: int, *, friends_of: UUID | None = None
    ) -> tuple[list[User], int]:
        """Свежие подписчики и их число; с `friends_of` — только друзья человека."""
        conditions = [PublicMember.public_id == public_id]
        if friends_of is not None:
            conditions.append(PublicMember.user_id.in_(friend_peer_ids(friends_of)))
        users = await self.session.scalars(
            select(User)
            .join(PublicMember, PublicMember.user_id == User.id)
            .where(*conditions)
            .order_by(PublicMember.id.desc())
            .limit(limit)
        )
        total = await self.session.scalar(
            select(func.count(PublicMember.id)).where(*conditions)
        )
        return list(users), total or 0

    async def subscription(self, public_id: UUID, viewer: UUID) -> tuple[int, bool]:
        count, subscribed = (
            await self.session.execute(
                select(
                    func.count(PublicMember.id),
                    func.count(PublicMember.id).filter(PublicMember.user_id == viewer),
                ).where(PublicMember.public_id == public_id)
            )
        ).one()
        return count, bool(subscribed)

    async def set_subscription(
        self, public: Public, viewer: UUID, *, subscribed: bool
    ) -> None:
        if subscribed:
            await self.add_member(public.id, viewer, PublicRole.MEMBER)
        else:
            await self.session.execute(
                delete(PublicMember).where(
                    PublicMember.public_id == public.id, PublicMember.user_id == viewer
                )
            )
        public.members_count, _ = await self.subscription(public.id, viewer)

    async def add_member(self, public_id: UUID, viewer: UUID, role: PublicRole) -> None:
        await self.session.execute(
            insert(PublicMember)
            .values(public_id=public_id, user_id=viewer, role=role)
            .on_conflict_do_nothing(
                index_elements=[PublicMember.public_id, PublicMember.user_id]
            )
        )

    async def create(
        self,
        owner_id: UUID,
        slug: str,
        name: str,
        description: str | None,
        category: str | None,
    ) -> Public | None:
        """A new community, its owner the first member; None if the slug is taken."""
        public_id = await self.session.scalar(
            insert(Public)
            .values(
                owner_id=owner_id,
                slug=slug,
                name=name,
                description=description or None,
                category=category or None,
                members_count=1,
            )
            .on_conflict_do_nothing(index_elements=[Public.slug])
            .returning(Public.id)
        )
        if public_id is None:
            return None
        await self.add_member(public_id, owner_id, PublicRole.OWNER)
        return await self.public_by_slug(slug)

    async def set_avatar(
        self, public: Public, media_type: str, content: bytes, url: str
    ) -> None:
        avatar = await self.session.get(PublicAvatar, public.id)
        if avatar is None:
            self.session.add(
                PublicAvatar(
                    public_id=public.id, media_type=media_type, content=content
                )
            )
        else:
            avatar.media_type = media_type
            avatar.content = content
        public.avatar_url = url
        await self.session.flush()

    async def remove_avatar(self, public: Public) -> None:
        avatar = await self.session.get(PublicAvatar, public.id)
        if avatar is not None:
            await self.session.delete(avatar)
        public.avatar_url = None
        await self.session.flush()

    async def get_avatar(self, public_id: UUID) -> PublicAvatar | None:
        return await self.session.get(PublicAvatar, public_id)

    async def provision_gonets(self, owner_id: UUID) -> Public:
        await self.session.execute(
            insert(Public)
            .values(
                owner_id=owner_id,
                slug="gonets",
                name="Гонец",
                category="Новости проекта",
                description="Обновления проекта и обсуждение новых возможностей Гонца.",
            )
            .on_conflict_do_nothing(index_elements=[Public.slug])
        )
        return await self.public_by_slug("gonets", lock=True)
