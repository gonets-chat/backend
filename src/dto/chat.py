"""Описывает данные чатов и краткие сведения об их сообщениях."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from dto.base import WSServerEvent
from dto.message import MessageResponse
from dto.user import UserListItem
from enums import ChatRole, ChatType, WSEventType

GroupTitle = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
GROUP_LIMIT = 200


class ChatMemberDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    chat_id: UUID
    role: ChatRole
    user: UserListItem
    is_online: bool = False


class BaseDirectChat(BaseModel):
    type: ChatType = Field(default=ChatType.DIRECT)


class CreateDirectChat(BaseDirectChat):
    received_id: UUID


class UpdateDirectChat(BaseDirectChat):
    title: str


class ResponseDirectChat(BaseDirectChat):
    id: UUID
    title: str | None
    owner_id: UUID
    model_config = ConfigDict(from_attributes=True)
    members: list[ChatMemberDTO]
    last_message: MessageResponse | None = None


class BaseGroupChat(BaseModel):
    type: ChatType = Field(default=ChatType.GROUP)


class CreateGroupChat(BaseGroupChat):
    title: GroupTitle
    member_ids: list[UUID] = Field(min_length=1, max_length=GROUP_LIMIT - 1)


class UpdateGroupChat(BaseModel):
    title: GroupTitle


class AddGroupMembers(BaseModel):
    user_ids: list[UUID] = Field(min_length=1, max_length=GROUP_LIMIT - 1)


class ChatChangedEventData(BaseModel):
    """Состав или название чата изменились: клиентам стоит перечитать чат."""

    chat_id: UUID


class WSChatChangedEvent(WSServerEvent[ChatChangedEventData]):
    type: WSEventType = WSEventType.CHAT_CHANGED


class ResponseGroupChat(BaseGroupChat):
    id: UUID
    title: str | None
    owner_id: UUID
    model_config = ConfigDict(from_attributes=True)
    members: list[ChatMemberDTO]
    last_message: MessageResponse | None = None
    unread_count: int = 0
    current_user_id: UUID | None = None
