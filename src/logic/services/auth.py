"""Проверяет учётные данные и открывает, обновляет или отзывает сессию."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from uuid import UUID, uuid7

from dto.user import UserLogin, UserResponse
from exc import (
    InvalidCredentialsError,
    InvalidTokenError,
    RefreshConflictError,
    TokenExpiredError,
    UserBannedError,
)
from infrastructure.models import UserSession
from infrastructure.repositories.user import UserRepository
from infrastructure.repositories.user_session import UserSessionRepository
from tokens import (
    JwtTokens,
    create_access_token,
    create_refresh_token,
    verify_access_token,
    verify_refresh_token,
)

ACCESS_LIFETIME = timedelta(minutes=15)
REFRESH_LIFETIME = timedelta(days=7)
MAX_BCRYPT_PASSWORD_BYTES = 72


def _digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def _issue_tokens(user_id: UUID, session_id: UUID) -> JwtTokens:
    return JwtTokens(
        access_token=create_access_token(
            ACCESS_LIFETIME, user_id, session_id=session_id
        ),
        refresh_token=create_refresh_token(
            REFRESH_LIFETIME, user_id, session_id=session_id
        ),
    )


@dataclass(slots=True)
class AuthService:
    repository: UserRepository
    sessions: UserSessionRepository

    async def authorization(self, user: UserResponse) -> JwtTokens:
        session_id = uuid7()
        tokens = _issue_tokens(user.id, session_id)
        await self.sessions.start(
            UserSession(
                id=session_id,
                user_id=user.id,
                refresh_token_hash=_digest(tokens.refresh_token),
                expires_at=datetime.now(UTC) + REFRESH_LIFETIME,
            )
        )
        return tokens

    async def authenticate(self, credentials: UserLogin) -> UserResponse:
        user = await self.repository.get_user_by_username_or_email(
            username=credentials.username, email=credentials.email
        )
        if (
            not user
            or len(credentials.password.encode()) > MAX_BCRYPT_PASSWORD_BYTES
            or not user.verify_password(credentials.password)
        ):
            raise InvalidCredentialsError
        if user.banned_at is not None:
            raise UserBannedError
        return UserResponse.model_validate(user)

    async def refresh_tokens(self, refresh_token: str) -> JwtTokens:
        payload = verify_refresh_token(refresh_token).payload
        if payload.sid is None:
            raise InvalidTokenError
        user_id = UUID(payload.sub)
        session = await self.sessions.lock(payload.sid, user_id)
        if (
            session is None
            or session.is_blocked
            or session.expires_at <= datetime.now(UTC)
        ):
            raise InvalidTokenError
        if not compare_digest(session.refresh_token_hash, _digest(refresh_token)):
            raise RefreshConflictError
        tokens = _issue_tokens(user_id, session.id)
        await self.sessions.rotate(
            session, _digest(tokens.refresh_token), datetime.now(UTC) + REFRESH_LIFETIME
        )
        return tokens

    async def revoke_other_sessions(
        self, user_id: UUID, keep_session_id: UUID | None
    ) -> None:
        await self.sessions.revoke_others(user_id, keep_session_id)

    async def revoke_session(
        self, access: str | None, refresh: str | None
    ) -> tuple[UUID, UUID] | None:
        payload = _session_for_logout(access, refresh)
        if payload is None:
            return None
        session_id, user_id = payload
        session = await self.sessions.lock(session_id, user_id)
        if session is not None and not session.is_blocked:
            await self.sessions.revoke(session)
            return user_id, session_id
        return None


def _session_for_logout(
    access: str | None, refresh: str | None
) -> tuple[UUID, UUID] | None:
    for token, verify in (
        (access, verify_access_token),
        (refresh, verify_refresh_token),
    ):
        if token is None:
            continue
        try:
            payload = verify(token).payload
        except InvalidTokenError, TokenExpiredError:
            continue
        if payload.sid is not None:
            return payload.sid, UUID(payload.sub)
    return None
