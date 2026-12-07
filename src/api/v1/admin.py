"""Админ-панель: доступна только пользователям с флагом is_admin."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status

from api.dependencies import SessionDep, VerifyAccessTokenDep
from dto.act_as import ActAsGrantItem
from dto.admin import (
    AdminComment,
    AdminCommunity,
    AdminCommunityUpdate,
    AdminContentUpdate,
    AdminPage,
    AdminPost,
    AdminStats,
    AdminUser,
    AdminUserUpdate,
)
from infrastructure.repositories.admin import AdminRepository
from infrastructure.repositories.post import PostRepository
from infrastructure.repositories.user_session import UserSessionRepository
from logic.services.act_as import ActAsService
from logic.services.admin import AdminService
from socket_app.connection_manager import connection_manager


def get_admin_service(session: SessionDep) -> AdminService:
    return AdminService(
        AdminRepository(session),
        PostRepository(session),
        UserSessionRepository(session),
    )


AdminServiceDep = Annotated[AdminService, Depends(get_admin_service)]


async def require_admin(token: VerifyAccessTokenDep, service: AdminServiceDep) -> UUID:
    user_id = UUID(token.payload.sub)
    await service.require_admin(user_id)
    return user_id


AdminIdDep = Annotated[UUID, Depends(require_admin)]
Search = Annotated[str | None, Query(max_length=100)]
Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]

admin_router = APIRouter(
    prefix="/admin", tags=["Admin"], dependencies=[Depends(require_admin)]
)


@admin_router.get("/me", status_code=status.HTTP_204_NO_CONTENT)
async def admin_access() -> None:
    """204 для админа, 403 для остальных: по ответу фронт показывает меню."""


@admin_router.get("/act-as-grants", summary="Журнал выдачи токенов act-as")
async def act_as_grants(session: SessionDep) -> list[ActAsGrantItem]:
    return await ActAsService(session).grants()


@admin_router.get("/stats")
async def stats(service: AdminServiceDep) -> AdminStats:
    return await service.stats(len(connection_manager.get_connections()))


@admin_router.get("/users")
async def users(
    service: AdminServiceDep, q: Search = None, offset: Offset = 0, limit: Limit = 30
) -> AdminPage[AdminUser]:
    return await service.users(q, offset, limit)


@admin_router.patch("/users/{user_id}")
async def update_user(
    user_id: UUID,
    change: AdminUserUpdate,
    actor: AdminIdDep,
    service: AdminServiceDep,
    tasks: BackgroundTasks,
) -> AdminUser:
    user, banned = await service.update_user(actor, user_id, change)
    if banned:
        tasks.add_task(connection_manager.close_user, user_id)
    return user


@admin_router.get("/posts")
async def posts(
    service: AdminServiceDep,
    *,
    q: Search = None,
    deleted: bool | None = None,
    offset: Offset = 0,
    limit: Limit = 30,
) -> AdminPage[AdminPost]:
    return await service.posts_page(q, offset, limit, deleted=deleted)


@admin_router.patch("/posts/{post_id}")
async def update_post(
    post_id: UUID, change: AdminContentUpdate, service: AdminServiceDep
) -> AdminPost:
    return await service.set_post_deleted(post_id, deleted=change.is_deleted)


@admin_router.get("/comments")
async def comments(
    service: AdminServiceDep,
    *,
    q: Search = None,
    deleted: bool | None = None,
    offset: Offset = 0,
    limit: Limit = 30,
) -> AdminPage[AdminComment]:
    return await service.comments_page(q, offset, limit, deleted=deleted)


@admin_router.patch("/comments/{comment_id}")
async def update_comment(
    comment_id: UUID, change: AdminContentUpdate, service: AdminServiceDep
) -> AdminComment:
    return await service.set_comment_deleted(comment_id, deleted=change.is_deleted)


@admin_router.get("/communities")
async def communities(
    service: AdminServiceDep, q: Search = None, offset: Offset = 0, limit: Limit = 30
) -> AdminPage[AdminCommunity]:
    return await service.communities_page(q, offset, limit)


@admin_router.patch("/communities/{public_id}")
async def update_community(
    public_id: UUID, change: AdminCommunityUpdate, service: AdminServiceDep
) -> AdminCommunity:
    return await service.update_community(public_id, change)
