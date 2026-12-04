from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from api.dependencies import (
    ChatServiceDep,
    MessageServiceDep,
    ServicesFactoryDep,
    VerifyAccessTokenDep,
)
from dto.chat import (
    AddGroupMembers,
    ChatChangedEventData,
    CreateDirectChat,
    CreateGroupChat,
    ResponseDirectChat,
    ResponseGroupChat,
    UpdateGroupChat,
    WSChatChangedEvent,
)
from dto.message import MessageCreate, MessageResponse, MessageUpdateDTO
from dto.pagination import CursorParams, Page
from socket_app.connection_manager import connection_manager

chat_router = APIRouter(prefix="/chat", tags=["Chat"])


# --- Direct Chat ---


@chat_router.post(
    "/direct",
    response_model=ResponseDirectChat,
    status_code=status.HTTP_200_OK,
    summary="Получить или создать личный чат",
)
async def get_or_create_direct_chat(
    chat: CreateDirectChat,
    service: ChatServiceDep,
    token: VerifyAccessTokenDep,
) -> ResponseDirectChat:
    return await service.get_or_create_direct_chat(
        chat=chat,
        owner_id=token.payload.sub,
    )


# --- Group Chat ---


async def _announce_change(user_ids: set[UUID], chat_id: UUID) -> None:
    """Сообщить участникам, что состав или название чата изменились."""
    await connection_manager.send_to_users(
        user_ids,
        WSChatChangedEvent(
            data=ChatChangedEventData(chat_id=chat_id)
        ).model_dump_json(),
    )


@chat_router.post(
    "/group",
    response_model=ResponseGroupChat,
    status_code=status.HTTP_201_CREATED,
    summary="Создать групповой чат",
)
async def create_group_chat(
    chat: CreateGroupChat,
    services_factory: ServicesFactoryDep,
    token: VerifyAccessTokenDep,
) -> ResponseGroupChat:
    async with services_factory() as services:
        created = await services.chat.create_group_chat(
            chat=chat, owner_id=token.payload.sub
        )
    await _announce_change({member.user_id for member in created.members}, created.id)
    return created


@chat_router.patch(
    "/group/{chat_id}",
    response_model=ResponseGroupChat,
    summary="Обновить групповой чат",
)
async def update_group_chat(
    chat_id: UUID,
    obj_in: UpdateGroupChat,
    services_factory: ServicesFactoryDep,
    token: VerifyAccessTokenDep,
) -> ResponseGroupChat:
    async with services_factory() as services:
        updated = await services.chat.update_group_chat(
            chat_id=chat_id, obj_in=obj_in, user_id=UUID(token.payload.sub)
        )
    await _announce_change({member.user_id for member in updated.members}, chat_id)
    return updated


@chat_router.post(
    "/group/{chat_id}/members",
    response_model=ResponseGroupChat,
    summary="Добавить участников в группу",
)
async def add_group_members(
    chat_id: UUID,
    obj_in: AddGroupMembers,
    services_factory: ServicesFactoryDep,
    token: VerifyAccessTokenDep,
) -> ResponseGroupChat:
    async with services_factory() as services:
        updated = await services.chat.add_group_members(
            chat_id=chat_id, actor_id=UUID(token.payload.sub), user_ids=obj_in.user_ids
        )
    await _announce_change({member.user_id for member in updated.members}, chat_id)
    return updated


@chat_router.delete(
    "/group/{chat_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Исключить участника или выйти из группы",
)
async def remove_group_member(
    chat_id: UUID,
    user_id: UUID,
    services_factory: ServicesFactoryDep,
    token: VerifyAccessTokenDep,
) -> None:
    async with services_factory() as services:
        before = await services.chat.get_member_ids(chat_id)
        await services.chat.remove_group_member(
            chat_id=chat_id, actor_id=UUID(token.payload.sub), target_id=user_id
        )
    # Убранный участник тоже получает событие и закрывает чат.
    await _announce_change(before, chat_id)


@chat_router.delete(
    "/group/{chat_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить групповой чат",
)
async def delete_group_chat(
    chat_id: UUID,
    services_factory: ServicesFactoryDep,
    token: VerifyAccessTokenDep,
) -> None:
    async with services_factory() as services:
        before = await services.chat.get_member_ids(chat_id)
        await services.chat.delete_group_chat(
            chat_id=chat_id, user_id=UUID(token.payload.sub)
        )
    await _announce_change(before, chat_id)


@chat_router.post(
    "/{chat_id}/messages",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Отправить сообщение",
)
async def send_message(
    chat_id: UUID,
    obj: MessageCreate,
    service: MessageServiceDep,
    token: VerifyAccessTokenDep,
) -> MessageResponse:
    return await service.create_message_in_db(
        obj=obj.model_copy(update={"chat_id": chat_id}),
        sender_id=UUID(token.payload.sub),
    )


@chat_router.get(
    "/{chat_id}/messages",
    response_model=Page[MessageResponse],
    summary="Получить страницу сообщений чата",
)
async def get_chat_messages(
    chat_id: UUID,
    params: Annotated[CursorParams, Query()],
    service: MessageServiceDep,
    token: VerifyAccessTokenDep,
) -> Page[MessageResponse]:
    """Без курсора — последние сообщения; `before` — старше; `after` — новее."""
    return await service.get_chat_messages(
        chat_id=chat_id,
        user_id=UUID(token.payload.sub),
        params=params,
    )


@chat_router.patch(
    "/messages/{message_id}",
    response_model=MessageResponse,
    summary="Редактировать сообщение",
)
async def update_message(
    message_id: UUID,
    obj_in: MessageUpdateDTO,
    service: MessageServiceDep,
    token: VerifyAccessTokenDep,
) -> MessageResponse:
    return await service.update_message(
        message_id=message_id,
        obj_in=obj_in,
        user_id=UUID(token.payload.sub),
    )


@chat_router.delete(
    "/messages/{message_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить сообщение",
)
async def delete_message(
    message_id: UUID,
    service: MessageServiceDep,
    token: VerifyAccessTokenDep,
) -> None:
    await service.delete_message(
        message_id=message_id,
        user_id=UUID(token.payload.sub),
    )


@chat_router.get(
    "/all",
    response_model=list[ResponseGroupChat],
    summary="Получить все чаты пользователя",
)
async def get_all_chats(
    service: ChatServiceDep,
    token: VerifyAccessTokenDep,
) -> list[ResponseGroupChat] | list[None]:
    return await service.get_all_chats(user_id=UUID(token.payload.sub))
