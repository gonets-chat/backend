"""Admin panel: who gets in, bans, and moderation of posts and comments."""

# ruff: noqa: S101, S106, PLR2004
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.dependencies import verify_access_token_dep
from api.exception_handlers import setup_exception_handlers
from api.v1.admin import admin_router, get_admin_service
from dto.admin import AdminCommunityUpdate, AdminUserUpdate
from dto.user import UserLogin
from exc import AdminRequiredError, AdminSelfActionError, UserBannedError
from infrastructure.models import Post, PostComment, Public, User
from infrastructure.repositories.admin import AdminRepository
from infrastructure.repositories.post import PostRepository
from infrastructure.repositories.user import UserRepository
from infrastructure.repositories.user_session import UserSessionRepository
from logic.services.admin import AdminService
from logic.services.auth import AuthService
from tokens import AccessToken, create_access_token, verify_access_token
from utils import hash_password


def person(name: str, *, is_admin: bool = False) -> User:
    return User(
        id=uuid4(),
        username=name,
        first_name=name.title(),
        second_name="Test",
        email=f"{name}@example.com",
        hashed_password=hash_password("password-123"),
        is_admin=is_admin,
        created_at=datetime.now(UTC),
    )


def service_with(admin: AdminRepository) -> tuple[AdminService, AsyncMock]:
    sessions = AsyncMock(spec=UserSessionRepository)
    posts = AsyncMock(spec=PostRepository)
    posts.count_comments.return_value = 0
    return AdminService(admin, posts, sessions), sessions


@pytest.mark.asyncio
async def test_regular_user_is_not_admin() -> None:
    admin = AsyncMock(spec=AdminRepository)
    admin.user.return_value = person("anna")
    service, _ = service_with(admin)

    with pytest.raises(AdminRequiredError):
        await service.require_admin(uuid4())


@pytest.mark.asyncio
async def test_banned_admin_loses_access() -> None:
    admin = AsyncMock(spec=AdminRepository)
    boss = person("boss", is_admin=True)
    boss.banned_at = datetime.now(UTC)
    admin.user.return_value = boss
    service, _ = service_with(admin)

    with pytest.raises(AdminRequiredError):
        await service.require_admin(boss.id)


@pytest.mark.asyncio
async def test_ban_marks_user_and_ends_all_sessions() -> None:
    admin = AsyncMock(spec=AdminRepository)
    target = person("spammer")
    admin.user.return_value = target
    service, sessions = service_with(admin)

    user, banned = await service.update_user(
        uuid4(), target.id, AdminUserUpdate(banned=True)
    )

    assert banned
    assert user.banned_at is not None
    sessions.revoke_others.assert_awaited_once_with(target.id, None)


@pytest.mark.asyncio
async def test_unban_clears_mark_without_touching_sessions() -> None:
    admin = AsyncMock(spec=AdminRepository)
    target = person("spammer")
    target.banned_at = datetime.now(UTC)
    admin.user.return_value = target
    service, sessions = service_with(admin)

    user, banned = await service.update_user(
        uuid4(), target.id, AdminUserUpdate(banned=False)
    )

    assert not banned
    assert user.banned_at is None
    sessions.revoke_others.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change", [AdminUserUpdate(banned=True), AdminUserUpdate(is_admin=False)]
)
async def test_admin_cannot_ban_or_demote_self(change: AdminUserUpdate) -> None:
    admin = AsyncMock(spec=AdminRepository)
    me = person("boss", is_admin=True)
    admin.user.return_value = me
    service, _ = service_with(admin)

    with pytest.raises(AdminSelfActionError):
        await service.update_user(me.id, me.id, change)
    assert me.is_admin


@pytest.mark.asyncio
async def test_deleting_comment_recounts_post_comments() -> None:
    admin = AsyncMock(spec=AdminRepository)
    author = person("anna")
    post = Post(id=uuid4(), author_id=author.id, content="hi", comments_count=3)
    comment = PostComment(
        id=uuid4(),
        post_id=post.id,
        author_id=author.id,
        content="spam",
        is_deleted=False,
        created_at=datetime.now(UTC),
    )
    admin.comment.return_value = (comment, author)
    admin.lock_post.return_value = post
    service, _ = service_with(admin)
    service.posts.count_comments.return_value = 2

    result = await service.set_comment_deleted(comment.id, deleted=True)

    assert result.is_deleted
    assert comment.is_deleted
    assert post.comments_count == 2


@pytest.mark.asyncio
async def test_community_can_be_verified_and_hidden() -> None:
    admin = AsyncMock(spec=AdminRepository)
    owner = person("owner")
    public = Public(
        id=uuid4(),
        slug="memes",
        name="Memes",
        owner_id=owner.id,
        members_count=5,
        posts_count=1,
        is_verified=False,
        is_private=False,
        is_deleted=False,
        created_at=datetime.now(UTC),
    )
    admin.community.return_value = (public, owner)
    service, _ = service_with(admin)

    result = await service.update_community(
        public.id, AdminCommunityUpdate(is_verified=True, is_deleted=True)
    )

    assert result.is_verified
    assert result.is_deleted


@pytest.mark.asyncio
async def test_banned_user_cannot_log_in() -> None:
    users = AsyncMock(spec=UserRepository)
    banned = person("spammer")
    banned.banned_at = datetime.now(UTC)
    users.get_user_by_username_or_email.return_value = banned
    auth = AuthService(users, AsyncMock(spec=UserSessionRepository))

    with pytest.raises(UserBannedError):
        await auth.authenticate(UserLogin(username="spammer", password="password-123"))


@pytest.fixture
def api() -> Iterator[tuple[TestClient, AsyncMock]]:
    user_id = uuid4()
    token = verify_access_token(
        create_access_token(timedelta(minutes=5), user_id, session_id=uuid4())
    )
    admin = AsyncMock(spec=AdminRepository)
    service, _ = service_with(admin)
    app = FastAPI()
    setup_exception_handlers(app)
    app.include_router(admin_router)

    def current_token() -> AccessToken:
        return token

    app.dependency_overrides[verify_access_token_dep] = current_token
    app.dependency_overrides[get_admin_service] = lambda: service
    with TestClient(app) as client:
        yield client, admin


def test_api_answers_403_to_regular_user(api: tuple[TestClient, AsyncMock]) -> None:
    client, admin = api
    admin.user.return_value = person("anna")

    for path in ("/admin/me", "/admin/stats", "/admin/users", "/admin/posts"):
        assert client.get(path).status_code == 403
    admin.users.assert_not_awaited()


def test_api_lets_admin_in(api: tuple[TestClient, AsyncMock]) -> None:
    client, admin = api
    admin.user.return_value = person("boss", is_admin=True)
    admin.users.return_value = ([person("anna")], 1)

    assert client.get("/admin/me").status_code == 204
    response = client.get("/admin/users", params={"q": "an"})

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["username"] == "anna"
