"""Описывает заявки, списки друзей и результаты поиска."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from dto.base import DTOBase
from dto.user import UserListItem


class FriendRequestSent(BaseModel):
    sender_id: UUID = Field(..., description="ID отправителя заявки (user_id в БД)")
    target_user_id: UUID = Field(
        ..., description="ID получателя заявки (target_user_id в БД)"
    )


class FriendRequestAccept(BaseModel):
    # Для принятия заявки обычно нужен ID самой связи (UserRelation.id)
    # либо ID того, чью заявку мы принимаем.
    relation_id: UUID = Field(..., description="ID записи из таблицы user_relations")


class FriendRequestReject(BaseModel):
    relation_id: UUID


class UserBlockRequest(BaseModel):
    # ID пользователя, которого мы хотим отправить в ЧС
    target_user_id: UUID


class UserUnblockRequest(BaseModel):
    # ID пользователя, которого мы хотим убрать из ЧС
    target_user_id: UUID


class FriendshipState(BaseModel):
    status: Literal["none", "incoming", "outgoing", "friend", "unavailable"] = "none"
    relation_id: UUID | None = None


class FriendshipChange(DTOBase):
    action: Literal["request", "accept", "reject", "cancel", "remove"]
    relation_id: UUID | None = None


class FriendPerson(UserListItem):
    friendship: FriendshipState
    is_online: bool = False


class FriendsList(BaseModel):
    friends: list[FriendPerson]
    incoming: list[FriendPerson]
    outgoing: list[FriendPerson]


class PeoplePage(BaseModel):
    items: list[FriendPerson]
    next_after: UUID | None


class PeopleSearch(DTOBase):
    q: str = Field(default="", max_length=100)
    after: UUID | None = None
    limit: int = Field(default=24, ge=1, le=50)
    with_photo: bool = False
    sort_by: Literal["name", "surname"] = "name"
