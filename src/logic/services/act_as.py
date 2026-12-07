"""Выдаёт короткие токены тестовых аккаунтов: так программа действует от их имени."""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from dto.act_as import ActAsGrantItem, ActAsToken, ActAsUser
from exc import ActAsNotTestAccountError
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import ActAsGrant, User, UserSession
from tokens import create_access_token

GRANTS_SHOWN = 100


@dataclass(slots=True)
class ActAsService:
    session: AsyncSession

    async def test_users(self) -> list[ActAsUser]:
        users = await self.session.scalars(
            select(User)
            .where(User.is_test.is_(True), User.banned_at.is_(None))
            .order_by(User.username)
        )
        return [ActAsUser.model_validate(user) for user in users]

    async def issue(self, user_id: UUID, ip: str | None) -> ActAsToken:
        """A session of its own, marked act-as, with no refresh token to extend it."""
        user = await self.session.get(User, user_id)
        if user is None:
            raise UserNotFoundError(user_id=user_id)
        if not user.is_test or user.banned_at is not None:
            raise ActAsNotTestAccountError(user_id=user_id)

        lifetime = timedelta(minutes=settings.ACT_AS_TOKEN_MINUTES)
        expires_at = datetime.now(UTC) + lifetime
        session_id = uuid7()
        self.session.add(
            UserSession(
                id=session_id,
                user_id=user.id,
                # Never handed out: the column only has to hold something unique.
                refresh_token_hash=sha256(secrets.token_bytes(32)).hexdigest(),
                ip_address=ip,
                user_agent="act-as",
                expires_at=expires_at,
                act_as=True,
            )
        )
        self.session.add(
            ActAsGrant(
                user_id=user.id,
                session_id=session_id,
                ip_address=ip,
                expires_at=expires_at,
            )
        )
        await self.session.flush()
        return ActAsToken(
            access_token=create_access_token(lifetime, user.id, session_id=session_id),
            expires_at=expires_at,
            user=ActAsUser.model_validate(user),
        )

    async def grants(self) -> list[ActAsGrantItem]:
        rows = await self.session.execute(
            select(ActAsGrant, User.username)
            .join(User, User.id == ActAsGrant.user_id)
            .order_by(ActAsGrant.created_at.desc())
            .limit(GRANTS_SHOWN)
        )
        return [
            ActAsGrantItem(
                id=grant.id,
                user_id=grant.user_id,
                username=username,
                ip_address=grant.ip_address,
                created_at=grant.created_at,
                expires_at=grant.expires_at,
            )
            for grant, username in rows
        ]
