"""Хранит состав чатов и находит получателей событий присутствия."""

from uuid import UUID

from sqlalchemy import and_, select, update
from sqlalchemy.orm import aliased

from infrastructure.base import BaseRepository
from infrastructure.models import ChatMember
from infrastructure.repositories.relations import friend_peer_ids


class ChatMemberRepository(BaseRepository[ChatMember]):
    model = ChatMember

    async def get_by_chat_and_user(
        self,
        chat_id: UUID,
        user_id: UUID,
    ) -> ChatMember | None:
        return await self._get_one_or_none(
            and_(
                self.model.chat_id == chat_id,
                self.model.user_id == user_id,
            )
        )

    async def advance_read_cursor(
        self, chat_id: UUID, user_id: UUID, through_id: UUID
    ) -> bool:
        """Сдвигает вперёд отметку прочитанного; назад она не возвращается."""
        result = await self.session.execute(
            update(self.model)
            .where(
                self.model.chat_id == chat_id,
                self.model.user_id == user_id,
                (self.model.last_read_id.is_(None))
                | (self.model.last_read_id < through_id),
            )
            .values(last_read_id=through_id)
        )
        return result.rowcount > 0

    async def get_member_ids(self, chat_id: UUID) -> set[UUID]:
        result = await self.session.execute(
            select(self.model.user_id).where(self.model.chat_id == chat_id)
        )
        return set(result.scalars())

    async def get_presence_recipient_ids(self, user_id: UUID) -> set[UUID]:
        member = aliased(self.model)
        shared_member = aliased(self.model)

        stmt = (
            select(shared_member.user_id)
            .join(member, member.chat_id == shared_member.chat_id)
            .where(
                member.user_id == user_id,
                shared_member.user_id != user_id,
            )
            .distinct()
        )
        result = await self.session.execute(stmt.union(friend_peer_ids(user_id)))
        return set(result.scalars())
