"""Описывает публичный профиль сообщества и страницу его записей."""

from dto.base import DTOBase
from dto.feed import FeedPage, PostCommunity


class CommunityProfile(PostCommunity):
    description: str | None
    category: str | None
    members_count: int
    subscribed: bool
    can_publish: bool


class CommunityPage(DTOBase):
    community: CommunityProfile
    feed: FeedPage
