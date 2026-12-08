"""Проверяет права на сообщения и выполняет операции с перепиской."""

from dataclasses import dataclass
from uuid import UUID

from dto.e2e import E2EPayload
from dto.message import (
    AttachmentInfo,
    AttachmentMessageCreate,
    ForwardMessage,
    MessageCreate,
    MessageResponse,
    MessageUpdateDTO,
    ReplyPreview,
)
from dto.pagination import CursorParams, Page
from enums import ChatType
from exc import (
    AttachmentChatTypeError,
    E2EMembersChangedError,
    E2ERequiredError,
    MessageNotFoundError,
    ReadReceiptPermissionError,
)
from infrastructure.repositories.message import MessageRepository
from logic.services.chat_access import ChatAccessService


@dataclass(slots=True)
class MessageService:
    message_repository: MessageRepository
    access_service: ChatAccessService

    async def _check_cipher(self, chat_id: UUID, e2e: E2EPayload | None) -> None:
        """Ключ сообщения должен быть у каждого участника чата — и только у них."""
        if e2e is None:
            return
        members = await self.access_service.chat_member_repository.get_member_ids(
            chat_id
        )
        if set(e2e.keys) != members:
            raise E2EMembersChangedError

    async def _reply_snapshot(
        self, chat_id: UUID, reply_to_id: UUID | None
    ) -> dict | None:
        """Цитата для ответа; отвечать можно только на сообщение из того же чата."""
        if reply_to_id is None:
            return None
        target = await self.message_repository.get_by_id(reply_to_id)
        if target is None or target.chat_id != chat_id:
            raise MessageNotFoundError(message_id=reply_to_id)
        file = (target.attachments or {}).get("file")
        kind = "text"
        if file:
            kind = "photo" if file["media_type"].startswith("image/") else "file"
        return ReplyPreview(
            id=target.id,
            sender_id=target.sender_id,
            text=target.text[:200] or (file["name"][:200] if kind == "file" else ""),
            kind=kind,
        ).model_dump(mode="json")

    async def create_message_in_db(
        self, obj: MessageCreate, sender_id: UUID
    ) -> MessageResponse:
        await self.access_service.require_chat_member(
            chat_id=obj.chat_id,
            user_id=sender_id,
        )
        await self._check_cipher(obj.chat_id, obj.e2e)
        reply = await self._reply_snapshot(obj.chat_id, obj.reply_to_id)
        created = await self.message_repository.create(
            obj=obj, sender_id=sender_id, reply=reply
        )
        return MessageResponse.model_validate(created)

    async def forward_message(
        self, chat_id: UUID, obj: ForwardMessage, user_id: UUID
    ) -> MessageResponse:
        """Копия сообщения в другом чате с пометкой, кто написал оригинал."""
        await self.access_service.require_chat_member(chat_id, user_id)
        source = await self.message_repository.get_by_id(obj.message_id)
        if source is None:
            raise MessageNotFoundError(message_id=obj.message_id)
        await self.access_service.require_chat_member(source.chat_id, user_id)
        if source.e2e is not None and obj.e2e is None:
            raise E2ERequiredError
        await self._check_cipher(chat_id, obj.e2e)

        attachment = None
        file = (source.attachments or {}).get("file")
        if file:
            chat = await self.access_service.chat_repository.get_by_id(chat_id)
            if chat is None or chat.type != ChatType.DIRECT:
                raise AttachmentChatTypeError
            content = await self.message_repository.get_file(source.id)
            if content is None:
                raise MessageNotFoundError(message_id=obj.message_id)
            attachment = (AttachmentInfo.model_validate(file), content.content)

        author = source.forwarded_from or await self.message_repository.get_author_name(
            source.sender_id
        )
        created = await self.message_repository.create(
            AttachmentMessageCreate(
                chat_id=chat_id,
                client_id=obj.client_id,
                text="" if obj.e2e else source.text,
                e2e=obj.e2e,
            ),
            user_id,
            attachment,
            forwarded_from=author,
        )
        return MessageResponse.model_validate(created)

    async def create_attachment_message(
        self,
        obj: AttachmentMessageCreate,
        sender_id: UUID,
        info: AttachmentInfo,
        content: bytes,
    ) -> MessageResponse:
        await self.access_service.require_chat_member(obj.chat_id, sender_id)
        chat = await self.access_service.chat_repository.get_by_id(obj.chat_id)
        if chat is None or chat.type != ChatType.DIRECT:
            raise AttachmentChatTypeError
        await self._check_cipher(obj.chat_id, obj.e2e)
        reply = await self._reply_snapshot(obj.chat_id, obj.reply_to_id)
        created = await self.message_repository.create(
            obj, sender_id, (info, content), reply=reply
        )
        return MessageResponse.model_validate(created)

    async def get_attachment(
        self, chat_id: UUID, message_id: UUID, user_id: UUID
    ) -> tuple[AttachmentInfo, bytes]:
        await self.access_service.require_chat_member(chat_id, user_id)
        message = await self.message_repository.get_by_id(message_id)
        if message is None or message.chat_id != chat_id:
            raise MessageNotFoundError(message_id=message_id)
        attachment = MessageResponse.model_validate(message).attachment
        file = (
            await self.message_repository.get_file(message_id) if attachment else None
        )
        if attachment is None or file is None:
            raise MessageNotFoundError(message_id=message_id)
        return attachment, file.content

    async def get_chat_messages(
        self,
        chat_id: UUID,
        user_id: UUID,
        params: CursorParams,
    ) -> Page[MessageResponse]:
        await self.access_service.require_chat_member(
            chat_id=chat_id,
            user_id=user_id,
        )
        page = await self.message_repository.get_page(chat_id=chat_id, params=params)
        return page.map(MessageResponse.model_validate)

    async def get_chat_media(
        self,
        chat_id: UUID,
        user_id: UUID,
        *,
        photos: bool,
        params: CursorParams,
    ) -> Page[MessageResponse]:
        await self.access_service.require_chat_member(chat_id=chat_id, user_id=user_id)
        page = await self.message_repository.get_media_page(
            chat_id, photos=photos, params=params
        )
        return page.map(MessageResponse.model_validate)

    async def update_message(
        self,
        message_id: UUID,
        obj_in: MessageUpdateDTO,
        user_id: UUID,
    ) -> MessageResponse:
        message = await self.access_service.require_message_author(
            message_id=message_id,
            user_id=user_id,
        )
        if obj_in.is_read is not None:
            raise ReadReceiptPermissionError(user_id=user_id)
        if message.e2e is not None and obj_in.text is not None:
            raise E2ERequiredError
        await self._check_cipher(message.chat_id, obj_in.e2e)
        normalized_obj = obj_in.model_copy(update={"message_id": message_id})
        updated = await self.message_repository.update(obj_in=normalized_obj)
        if updated is None:
            raise MessageNotFoundError(message_id=message_id)
        return MessageResponse.model_validate(updated)

    async def mark_chat_read(
        self, chat_id: UUID, user_id: UUID, through_id: UUID
    ) -> bool:
        await self.access_service.require_chat_member(chat_id=chat_id, user_id=user_id)
        message = await self.message_repository.get_by_id(through_id)
        if message is None or message.chat_id != chat_id:
            raise MessageNotFoundError(message_id=through_id)
        chat = await self.access_service.chat_repository.get_by_id(chat_id)
        if chat is not None and chat.type == ChatType.GROUP:
            return await self.access_service.chat_member_repository.advance_read_cursor(
                chat_id, user_id, through_id
            )
        return await self.message_repository.mark_chat_read(
            chat_id, user_id, through_id
        )

    async def delete_message(
        self,
        message_id: UUID,
        user_id: UUID,
    ) -> MessageResponse:
        message = await self.access_service.require_message_delete_permission(
            message_id=message_id,
            user_id=user_id,
        )
        response = MessageResponse.model_validate(message)
        deleted = await self.message_repository.delete(obj_id=message_id)
        if not deleted:
            raise MessageNotFoundError(message_id=message_id)
        return response
