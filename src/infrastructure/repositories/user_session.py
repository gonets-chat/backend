"""Хранит проверочные значения refresh-токенов и состояние сессий."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update

from config import settings
from infrastructure.base import BaseRepository
from infrastructure.models import UserSession


class UserSessionRepository(BaseRepository[UserSession]):
    model = UserSession

    async def start(self, session: UserSession) -> None:
        self.session.add(session)
        await self.session.flush()

    async def lock(self, session_id: UUID, user_id: UUID) -> UserSession | None:
        return await self.session.scalar(
            select(UserSession)
            .where(UserSession.id == session_id, UserSession.user_id == user_id)
            .with_for_update()
        )

    async def active(self, session_id: UUID, user_id: UUID) -> bool:
        return bool(
            await self.session.scalar(
                select(UserSession.id).where(
                    UserSession.id == session_id,
                    UserSession.user_id == user_id,
                    UserSession.is_blocked.is_(False),
                    UserSession.expires_at > func.now(),
                    # Act-as sessions die the moment the switch goes off.
                    *(
                        ()
                        if settings.ACT_AS_ENABLED
                        else (UserSession.act_as.is_(False),)
                    ),
                )
            )
        )

    async def rotate(
        self, session: UserSession, token_hash: str, expires_at: datetime
    ) -> None:
        session.refresh_token_hash = token_hash
        session.expires_at = expires_at
        await self.session.flush()

    async def revoke_others(self, user_id: UUID, keep_session_id: UUID | None) -> None:
        """Выходит на всех устройствах, кроме текущего."""
        stmt = update(UserSession).where(
            UserSession.user_id == user_id, UserSession.is_blocked.is_(False)
        )
        if keep_session_id is not None:
            stmt = stmt.where(UserSession.id != keep_session_id)
        await self.session.execute(stmt.values(is_blocked=True))

    async def revoke(self, session: UserSession) -> None:
        session.is_blocked = True
        await self.session.flush()
