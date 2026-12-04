from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from dto.user import UserResponse
from exc import InvalidTokenError, RefreshConflictError
from infrastructure.repositories.user import UserRepository
from infrastructure.repositories.user_session import UserSessionRepository
from logic.services.auth import AuthService
from tokens import verify_access_token, verify_refresh_token


@pytest.fixture
def sessions() -> AsyncMock:
    return AsyncMock(spec=UserSessionRepository)


@pytest.fixture
def auth(sessions: AsyncMock) -> AuthService:
    return AuthService(AsyncMock(spec=UserRepository), sessions)


@pytest.fixture
def user() -> UserResponse:
    return UserResponse(
        id=uuid4(),
        username="session_user",
        email="session_user@example.com",
        first_name="Session",
        second_name="User",
    )


@pytest.mark.asyncio
async def test_login_binds_cookies_to_session_and_stores_only_digest(
    auth: AuthService, sessions: AsyncMock, user: UserResponse
) -> None:
    tokens = await auth.authorization(user)
    row = sessions.start.await_args.args[0]

    assert row.user_id == user.id
    assert row.refresh_token_hash == sha256(tokens.refresh_token.encode()).hexdigest()
    assert verify_access_token(tokens.access_token).payload.sid == row.id
    assert verify_refresh_token(tokens.refresh_token).payload.sid == row.id


@pytest.mark.asyncio
async def test_refresh_keeps_session_id_and_rejects_replay(
    auth: AuthService, sessions: AsyncMock, user: UserResponse
) -> None:
    tokens = await auth.authorization(user)
    row = sessions.start.await_args.args[0]
    row.is_blocked = False
    sessions.lock.return_value = row

    rotated = await auth.refresh_tokens(tokens.refresh_token)

    assert verify_refresh_token(rotated.refresh_token).payload.sid == row.id
    assert rotated.refresh_token != tokens.refresh_token
    row.refresh_token_hash = sessions.rotate.await_args.args[1]
    with pytest.raises(RefreshConflictError):
        await auth.refresh_tokens(tokens.refresh_token)


@pytest.mark.asyncio
async def test_logout_can_revoke_using_refresh_and_rejects_next_rotation(
    auth: AuthService, sessions: AsyncMock, user: UserResponse
) -> None:
    tokens = await auth.authorization(user)
    row = sessions.start.await_args.args[0]
    row.expires_at = datetime.now(UTC) + timedelta(days=1)
    row.is_blocked = False
    sessions.lock.return_value = row

    assert await auth.revoke_session(None, tokens.refresh_token) == (user.id, row.id)
    sessions.revoke.assert_awaited_once_with(row)
    row.is_blocked = True
    with pytest.raises(InvalidTokenError):
        await auth.refresh_tokens(tokens.refresh_token)
