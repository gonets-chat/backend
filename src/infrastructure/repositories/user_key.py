"""Хранит открытые ключи людей и резервные копии их закрытых ключей."""

from uuid import UUID

from sqlalchemy import select

from infrastructure.base import BaseRepository
from infrastructure.models import ChatMember, UserKey


class UserKeyRepository(BaseRepository[UserKey]):
    model = UserKey

    async def get(self, user_id: UUID) -> UserKey | None:
        return await self.session.get(self.model, user_id)

    async def save(self, user_id: UUID, public_key: str, backup: dict) -> UserKey:
        key = await self.session.get(self.model, user_id, with_for_update=True)
        if key is None:
            key = UserKey(user_id=user_id, public_key=public_key, backup=backup)
            self.session.add(key)
        else:
            key.public_key = public_key
            key.backup = backup
        await self.session.flush()
        return key

    async def chat_keys(self, chat_id: UUID) -> list[tuple[UUID, str | None]]:
        """Все участники чата и их открытые ключи (None — шифрование не включено)."""
        rows = await self.session.execute(
            select(ChatMember.user_id, UserKey.public_key)
            .outerjoin(UserKey, UserKey.user_id == ChatMember.user_id)
            .where(ChatMember.chat_id == chat_id)
            .order_by(ChatMember.user_id)
        )
        return [(user_id, public_key) for user_id, public_key in rows]
