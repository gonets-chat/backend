"""Открывает поиск людей и управление дружбой для вошедших пользователей."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from api.dependencies import SessionDep, VerifyAccessTokenDep
from dto.friends import (
    FriendshipChange,
    FriendshipState,
    FriendsList,
    PeoplePage,
    PeopleSearch,
)
from infrastructure.repositories.relations import UserRelationRepository
from infrastructure.repositories.user import UserRepository
from logic.services.friends import FriendsService
from socket_app.connection_manager import connection_manager

friends_router = APIRouter(prefix="/users", tags=["Friends"])


def get_friends_service(session: SessionDep) -> FriendsService:
    return FriendsService(
        UserRelationRepository(session), UserRepository(session), connection_manager
    )


FriendsServiceDep = Annotated[FriendsService, Depends(get_friends_service)]


@friends_router.get("/friends")
async def get_friends(
    service: FriendsServiceDep, token: VerifyAccessTokenDep
) -> FriendsList:
    return await service.list(UUID(token.payload.sub))


@friends_router.get("/search")
async def search_people(
    service: FriendsServiceDep,
    token: VerifyAccessTokenDep,
    search: Annotated[PeopleSearch, Query()],
) -> PeoplePage:
    return await service.search(UUID(token.payload.sub), search)


@friends_router.get("/{user_id}/friendship")
async def get_friendship(
    user_id: UUID, service: FriendsServiceDep, token: VerifyAccessTokenDep
) -> FriendshipState:
    return await service.state(UUID(token.payload.sub), user_id)


@friends_router.post("/{user_id}/friendship")
async def change_friendship(
    user_id: UUID,
    change: FriendshipChange,
    service: FriendsServiceDep,
    token: VerifyAccessTokenDep,
) -> FriendshipState:
    return await service.change(UUID(token.payload.sub), user_id, change)
