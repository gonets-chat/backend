"""Показывает сообщества, управляет подпиской и правами публикации."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from dto.community import (
    CommunityCreate,
    CommunityMembers,
    CommunityPage,
    CommunityProfile,
    CommunityUpdate,
)
from dto.feed import FeedPost
from dto.user import UserListItem
from exc import (
    CommunityCreateForbiddenError,
    CommunityNotFoundError,
    CommunityPermissionError,
    CommunitySlugTakenError,
)
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import Public
from infrastructure.repositories.community import CommunityRepository
from logic.services.feed import FeedService


@dataclass(slots=True)
class CommunityService:
    communities: CommunityRepository
    feed: FeedService

    async def _profile(self, public: Public, viewer: UUID) -> CommunityProfile:
        count, subscribed = await self.communities.subscription(public.id, viewer)
        return CommunityProfile(
            slug=public.slug,
            name=public.name,
            avatar_url=public.avatar_url,
            category=public.category,
            description=public.description,
            members_count=count,
            subscribed=subscribed or public.owner_id == viewer,
            can_publish=public.owner_id == viewer,
        )

    async def list(self, viewer: UUID) -> list[CommunityProfile]:
        subscribed = await self.communities.subscribed_ids(viewer)
        return [
            CommunityProfile(
                slug=public.slug,
                name=public.name,
                avatar_url=public.avatar_url,
                category=public.category,
                description=public.description,
                members_count=public.members_count,
                subscribed=public.id in subscribed or public.owner_id == viewer,
                can_publish=public.owner_id == viewer,
            )
            for public in await self.communities.public_list()
        ]

    async def read(
        self, slug: str, viewer: UUID, before: UUID | None, limit: int
    ) -> CommunityPage:
        public = await self.communities.public_by_slug(slug)
        return CommunityPage(
            community=await self._profile(public, viewer),
            feed=await self.feed.read(viewer, before, limit, public_id=public.id),
        )

    async def members(self, slug: str, viewer: UUID, limit: int) -> CommunityMembers:
        public = await self.communities.public_by_slug(slug)
        members, total = await self.communities.members(public.id, limit)
        friends, friends_total = await self.communities.members(
            public.id, limit, friends_of=viewer
        )
        return CommunityMembers(
            members=[UserListItem.model_validate(user) for user in members],
            total=total,
            friends=[UserListItem.model_validate(user) for user in friends],
            friends_total=friends_total,
        )

    async def create(self, viewer: UUID, obj: CommunityCreate) -> CommunityProfile:
        """Test accounts (acting for a program) and admins may; the creator owns it."""
        user = await self.feed.users.get_by_id(viewer)
        if user is None:
            raise UserNotFoundError(user_id=viewer)
        if not (user.is_test or user.is_admin):
            raise CommunityCreateForbiddenError(viewer)
        public = await self.communities.create(
            viewer, obj.slug, obj.name, obj.description, obj.category
        )
        if public is None:
            raise CommunitySlugTakenError
        return await self._profile(public, viewer)

    async def update(
        self, slug: str, viewer: UUID, obj: CommunityUpdate
    ) -> CommunityProfile:
        public = await self._owned(slug, viewer)
        if obj.name is not None:
            public.name = obj.name
        if obj.description is not None:
            public.description = obj.description or None
        if obj.category is not None:
            public.category = obj.category or None
        return await self._profile(public, viewer)

    async def _owned(self, slug: str, viewer: UUID) -> Public:
        public = await self.communities.public_by_slug(slug, lock=True)
        if public.owner_id != viewer:
            raise CommunityPermissionError(viewer)
        return public

    async def change_avatar(
        self, slug: str, viewer: UUID, media_type: str, content: bytes
    ) -> CommunityProfile:
        """The owner's picture; the version in its link makes browsers load it anew."""
        public = await self._owned(slug, viewer)
        version = hashlib.sha256(content).hexdigest()[:10]
        await self.communities.set_avatar(
            public, media_type, content, f"/feed/communities/{slug}/avatar?v={version}"
        )
        return await self._profile(public, viewer)

    async def remove_avatar(self, slug: str, viewer: UUID) -> CommunityProfile:
        public = await self._owned(slug, viewer)
        await self.communities.remove_avatar(public)
        return await self._profile(public, viewer)

    async def avatar(self, slug: str) -> tuple[str, bytes]:
        public = await self.communities.public_by_slug(slug)
        avatar = await self.communities.get_avatar(public.id)
        if avatar is None:
            raise CommunityNotFoundError
        return avatar.media_type, avatar.content

    async def subscribe(
        self, slug: str, viewer: UUID, *, subscribed: bool
    ) -> CommunityProfile:
        public = await self.communities.public_by_slug(slug, lock=True)
        if public.owner_id != viewer:
            await self.communities.set_subscription(
                public, viewer, subscribed=subscribed
            )
        return await self._profile(public, viewer)

    async def publish(
        self,
        slug: str,
        viewer: UUID,
        content: str,
        images: Sequence[tuple[str, bytes]] = (),
    ) -> FeedPost:
        public = await self.communities.public_by_slug(slug, lock=True)
        if public.owner_id != viewer:
            raise CommunityPermissionError(viewer)
        post = await self.feed.publish(viewer, content, public=public, images=images)
        public.posts_count += 1
        return post
