"""Показывает сообщества, управляет подпиской и правами публикации."""

from dataclasses import dataclass
from uuid import UUID

from dto.community import CommunityPage, CommunityProfile
from dto.feed import FeedPost, PostCreate
from exc import CommunityPermissionError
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

    async def subscribe(
        self, slug: str, viewer: UUID, *, subscribed: bool
    ) -> CommunityProfile:
        public = await self.communities.public_by_slug(slug, lock=True)
        if public.owner_id != viewer:
            await self.communities.set_subscription(
                public, viewer, subscribed=subscribed
            )
        return await self._profile(public, viewer)

    async def publish(self, slug: str, viewer: UUID, obj: PostCreate) -> FeedPost:
        public = await self.communities.public_by_slug(slug, lock=True)
        if public.owner_id != viewer:
            raise CommunityPermissionError(viewer)
        post = await self.feed.publish(viewer, obj, public=public)
        public.posts_count += 1
        return post
