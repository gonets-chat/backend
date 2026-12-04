"""Описывает данные сообщений и исходящие WebSocket-события сообщений."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import AliasPath, ConfigDict, Field, model_validator

from dto.base import DTOBase, WSServerEvent
from enums import WSEventType


class MessageBase(DTOBase):
    text: str = Field(min_length=1, max_length=4_000)


class MessageCreate(MessageBase):
    """Данные для создания сообщения."""

    chat_id: UUID
    client_id: UUID | None = None
    reply_to_id: UUID | None = None


class MessageUpdateDTO(DTOBase):
    """Данные для изменения сообщения."""

    message_id: UUID
    text: str | None = Field(default=None, min_length=1, max_length=4_000)
    is_read: bool | None = None

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if self.text is None and self.is_read is None:
            msg = "At least one message field must be changed."
            raise ValueError(msg)

        return self


class MessageDeleteData(DTOBase):
    message_id: UUID


class AttachmentInfo(DTOBase):
    name: str
    media_type: Literal["image/jpeg", "image/png", "image/webp", "application/pdf"]
    size: int


class AttachmentMessageCreate(DTOBase):
    chat_id: UUID
    client_id: UUID
    text: str = Field(default="", max_length=4_000)
    reply_to_id: UUID | None = None


class ForwardMessage(DTOBase):
    """Какое сообщение переслать; куда — в адресе запроса."""

    message_id: UUID
    client_id: UUID


class ReplyPreview(DTOBase):
    """Короткая цитата сообщения, на которое ответили."""

    id: UUID
    sender_id: UUID
    text: str = Field(default="", max_length=200)
    kind: Literal["text", "photo", "file"] = "text"


class MessageResponse(MessageBase):
    """Данные сохранённого сообщения."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    text: str = Field(max_length=4_000)
    chat_id: UUID
    sender_id: UUID
    client_id: UUID | None = None
    is_read: bool
    created_at: datetime
    updated_at: datetime | None = None
    edited_at: datetime | None = None
    attachment: AttachmentInfo | None = Field(
        default=None, validation_alias=AliasPath("attachments", "file")
    )
    reply: ReplyPreview | None = None
    forwarded_from: str | None = None


class MessageEventData(DTOBase):
    message: MessageResponse


class MessageDeletedData(DTOBase):
    message_id: UUID
    chat_id: UUID


class ChatReadData(DTOBase):
    chat_id: UUID
    through_id: UUID


class ChatReadEventData(ChatReadData):
    reader_id: UUID


class WSChatReadEvent(WSServerEvent[ChatReadEventData]):
    type: WSEventType = WSEventType.CHAT_READ


class ChatTypingData(DTOBase):
    chat_id: UUID


class ChatTypingEventData(ChatTypingData):
    user_id: UUID


class WSChatTypingEvent(WSServerEvent[ChatTypingEventData]):
    type: WSEventType = WSEventType.CHAT_TYPING


class WSMessageCreatedEvent(WSServerEvent[MessageEventData]):
    type: WSEventType = Field(default=WSEventType.MESSAGE_CREATED)


class WSMessageUpdatedEvent(WSServerEvent[MessageEventData]):
    type: WSEventType = Field(default=WSEventType.MESSAGE_UPDATED, frozen=True)


class WSMessageDeletedEvent(WSServerEvent[MessageDeletedData]):
    type: WSEventType = WSEventType.MESSAGE_DELETED
