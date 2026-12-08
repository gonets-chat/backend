"""Хранит сообщения, повторные отправки и прочитанность личных чатов."""

from collections.abc import Collection
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from dto.message import (
    AttachmentInfo,
    AttachmentMessageCreate,
    MessageCreate,
    MessageUpdateDTO,
)
from dto.pagination import CursorParams, Page
from enums import ChatType
from infrastructure.base import BaseRepository
from infrastructure.models import Chat, ChatMember, Message, MessageFile, User


class MessageRepository(BaseRepository[Message]):
    model = Message

    async def create(
        self,
        obj: MessageCreate | AttachmentMessageCreate,
        sender_id: UUID,
        attachment: tuple[AttachmentInfo, bytes] | None = None,
        *,
        reply: dict | None = None,
        forwarded_from: str | None = None,
    ) -> Message:
        e2e = obj.e2e.model_dump(mode="json") if obj.e2e is not None else None
        if obj.client_id is not None:
            stmt = (
                insert(self.model)
                .values(
                    chat_id=obj.chat_id,
                    sender_id=sender_id,
                    text=obj.text,
                    client_id=obj.client_id,
                    attachments={"file": attachment[0].model_dump()}
                    if attachment
                    else None,
                    reply=reply,
                    forwarded_from=forwarded_from,
                    e2e=e2e,
                )
                .on_conflict_do_nothing(constraint="uq_message_client_id")
                .returning(self.model)
            )
            message = await self.session.scalar(stmt)
            if message is not None:
                if attachment is not None:
                    self.session.add(
                        MessageFile(message_id=message.id, content=attachment[1])
                    )
                return message

            result = await self.session.scalars(
                select(self.model).where(
                    self.model.chat_id == obj.chat_id,
                    self.model.sender_id == sender_id,
                    self.model.client_id == obj.client_id,
                )
            )
            return result.one()

        message = Message(
            chat_id=obj.chat_id,
            sender_id=sender_id,
            text=obj.text,
            reply=reply,
            forwarded_from=forwarded_from,
            e2e=e2e,
        )
        return await self._create_with_object(obj=message)

    async def get_author_name(self, user_id: UUID) -> str | None:
        row = (
            await self.session.execute(
                select(User.first_name, User.second_name).where(User.id == user_id)
            )
        ).first()
        return " ".join(part for part in row if part) if row else None

    async def get_file(self, message_id: UUID) -> MessageFile | None:
        return await self.session.get(MessageFile, message_id)

    async def get_page(self, chat_id: UUID, params: CursorParams) -> Page[Message]:
        stmt = select(self.model).where(self.model.chat_id == chat_id)
        return await self._paginate(stmt, self.model.id, params)

    async def get_media_page(
        self, chat_id: UUID, *, photos: bool, params: CursorParams
    ) -> Page[Message]:
        """Сообщения с вложением: фото или остальные файлы."""
        media_type = self.model.attachments["file"]["media_type"].as_string()
        is_photo = media_type.startswith("image/")
        stmt = select(self.model).where(
            self.model.chat_id == chat_id,
            media_type.is_not(None),
            is_photo if photos else ~is_photo,
        )
        return await self._paginate(stmt, self.model.id, params)

    async def get_last_by_chat_ids(
        self, chat_ids: Collection[UUID]
    ) -> dict[UUID, Message]:
        """Последнее сообщение каждого чата одним запросом (DISTINCT ON)."""
        if not chat_ids:
            return {}

        stmt = (
            select(self.model)
            .where(self.model.chat_id.in_(chat_ids))
            .order_by(self.model.chat_id, self.model.id.desc())
            .distinct(self.model.chat_id)
        )
        messages = await self.session.scalars(stmt)
        return {message.chat_id: message for message in messages}

    async def get_unread_counts(
        self, chat_ids: Collection[UUID], user_id: UUID
    ) -> dict[UUID, int]:
        if not chat_ids:
            return {}
        stmt = (
            select(self.model.chat_id, func.count())
            .where(
                self.model.chat_id.in_(chat_ids),
                self.model.sender_id != user_id,
                self.model.is_read.is_(False),
            )
            .group_by(self.model.chat_id)
        )
        result = await self.session.execute(stmt)
        return dict(result.tuples().all())

    async def get_group_unread_counts(
        self, chat_ids: Collection[UUID], user_id: UUID
    ) -> dict[UUID, int]:
        """В группе прочитанное у каждого своё: считаем от отметки участника."""
        if not chat_ids:
            return {}
        stmt = (
            select(self.model.chat_id, func.count())
            .join(
                ChatMember,
                (ChatMember.chat_id == self.model.chat_id)
                & (ChatMember.user_id == user_id),
            )
            .where(
                self.model.chat_id.in_(chat_ids),
                self.model.sender_id != user_id,
                (ChatMember.last_read_id.is_(None))
                | (self.model.id > ChatMember.last_read_id),
            )
            .group_by(self.model.chat_id)
        )
        result = await self.session.execute(stmt)
        return dict(result.tuples().all())

    async def update(self, obj_in: MessageUpdateDTO) -> Message | None:
        message = await self.session.get(
            self.model, obj_in.message_id, with_for_update=True, populate_existing=True
        )
        if message is None:
            return None

        if obj_in.text is not None and message.text != obj_in.text:
            message.text = obj_in.text
            message.edited_at = datetime.now(UTC)
        if obj_in.e2e is not None:
            message.e2e = obj_in.e2e.model_dump(mode="json")
            message.edited_at = datetime.now(UTC)

        await self.session.flush()
        await self.session.refresh(message)
        return message

    async def delete(self, obj_id: UUID) -> bool:
        message = await self.session.get(self.model, obj_id)
        if message is None:
            return False
        await self.session.delete(message)
        await self.session.flush()
        return True

    async def mark_chat_read(
        self, chat_id: UUID, user_id: UUID, through_id: UUID
    ) -> bool:
        direct_chat = (
            select(Chat.id)
            .where(Chat.id == chat_id, Chat.type == ChatType.DIRECT)
            .exists()
        )
        stmt = (
            update(self.model)
            .where(
                direct_chat,
                self.model.chat_id == chat_id,
                self.model.id <= through_id,
                self.model.sender_id != user_id,
                self.model.is_read.is_(False),
            )
            .values(is_read=True)
            .execution_options(synchronize_session=False)
        )
        result = await self.session.execute(stmt)
        return result.rowcount > 0
