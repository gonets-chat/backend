"""Данные админ-панели: статистика, списки и изменения модерации."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator


class AdminStats(BaseModel):
    users_total: int
    users_new_day: int
    users_new_week: int
    users_banned: int
    users_online: int
    posts_total: int
    posts_new_day: int
    comments_total: int
    messages_total: int
    messages_new_day: int
    communities_total: int


class AdminUser(BaseModel):
    id: UUID
    username: str
    first_name: str
    second_name: str
    email: str
    avatar_url: str | None = None
    created_at: datetime
    last_seen_at: datetime | None = None
    email_verified_at: datetime | None = None
    is_admin: bool
    banned_at: datetime | None = None
    is_test: bool = False

    @field_validator("is_test", mode="before")
    @classmethod
    def unset_means_not_test(cls, value: bool | None) -> bool:  # noqa: FBT001
        # A user not yet written to the database has no value here.
        return bool(value)

    model_config = ConfigDict(from_attributes=True)


class AdminAuthor(BaseModel):
    id: UUID
    username: str
    first_name: str
    second_name: str

    model_config = ConfigDict(from_attributes=True)


class AdminPostCommunity(BaseModel):
    slug: str
    name: str


class AdminPost(BaseModel):
    id: UUID
    title: str | None = None
    content: str
    author: AdminAuthor
    community: AdminPostCommunity | None = None
    created_at: datetime
    likes_count: int
    comments_count: int
    is_deleted: bool


class AdminComment(BaseModel):
    id: UUID
    post_id: UUID
    content: str
    author: AdminAuthor
    created_at: datetime
    is_deleted: bool


class AdminCommunity(BaseModel):
    id: UUID
    slug: str
    name: str
    category: str | None = None
    owner: AdminAuthor
    members_count: int
    posts_count: int
    is_verified: bool
    is_private: bool
    is_deleted: bool
    created_at: datetime


class AdminPage[Item](BaseModel):
    items: list[Item]
    total: int


class AdminUserUpdate(BaseModel):
    banned: bool | None = None
    is_admin: bool | None = None
    is_test: bool | None = None


class AdminContentUpdate(BaseModel):
    is_deleted: bool


class AdminCommunityUpdate(BaseModel):
    is_deleted: bool | None = None
    is_verified: bool | None = None
