"""Описывает публичный профиль сообщества и страницу его записей."""

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, StringConstraints

from dto.base import DTOBase
from dto.feed import FeedPage, PostCommunity
from dto.user import UserListItem


class CommunityProfile(PostCommunity):
    description: str | None
    category: str | None
    members_count: int
    subscribed: bool
    can_publish: bool


class CommunityPage(DTOBase):
    community: CommunityProfile
    feed: FeedPage


class CommunityMembers(DTOBase):
    """Последние подписчики и друзья зрителя среди них."""

    members: list[UserListItem]
    total: int
    friends: list[UserListItem]
    friends_total: int


# A community's address: /communities/<slug>. Latin letters, digits, inner dashes.
Slug = Annotated[
    str,
    # Lowered before the pattern is checked: "Kino-Club" becomes "kino-club".
    BeforeValidator(
        lambda value: value.strip().lower() if isinstance(value, str) else value
    ),
    StringConstraints(
        min_length=3, max_length=40, pattern=r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$"
    ),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Category = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]


class CommunityCreate(BaseModel):
    slug: Slug
    name: Name
    description: Description | None = None
    category: Category | None = None


class CommunityUpdate(BaseModel):
    """Only what is sent changes; an empty description or category clears it."""

    name: Name | None = None
    description: Description | None = None
    category: Category | None = None
