"""Открывает публичные страницы сообществ, подписки и публикации."""

from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
    status,
)

from api.dependencies import SessionDep, VerifyAccessTokenDep, verify_access_token_dep
from api.images import read_avatar, read_post_images
from api.v1.feed import get_feed_service
from dto.community import (
    CommunityCreate,
    CommunityMembers,
    CommunityPage,
    CommunityProfile,
    CommunityUpdate,
)
from dto.feed import FeedPost, PostCreate
from infrastructure.repositories.community import CommunityRepository
from logic.services.community import CommunityService

community_router = APIRouter(prefix="/feed/communities", tags=["Communities"])


def get_community_service(session: SessionDep) -> CommunityService:
    return CommunityService(CommunityRepository(session), get_feed_service(session))


CommunityServiceDep = Annotated[CommunityService, Depends(get_community_service)]


@community_router.get("")
async def list_communities(
    service: CommunityServiceDep, token: VerifyAccessTokenDep
) -> list[CommunityProfile]:
    return await service.list(UUID(token.payload.sub))


@community_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Создать сообщество (тестовые аккаунты и администраторы)",
)
async def create_community(
    obj: CommunityCreate, service: CommunityServiceDep, token: VerifyAccessTokenDep
) -> CommunityProfile:
    return await service.create(UUID(token.payload.sub), obj)


@community_router.patch("/{slug}", summary="Изменить сообщество (владелец)")
async def update_community(
    slug: str,
    obj: CommunityUpdate,
    service: CommunityServiceDep,
    token: VerifyAccessTokenDep,
) -> CommunityProfile:
    return await service.update(slug, UUID(token.payload.sub), obj)


@community_router.post("/{slug}/avatar", summary="Загрузить картинку сообщества")
async def upload_avatar(
    slug: str,
    file: UploadFile,
    service: CommunityServiceDep,
    token: VerifyAccessTokenDep,
) -> CommunityProfile:
    media_type, content = await read_avatar(file)
    return await service.change_avatar(
        slug, UUID(token.payload.sub), media_type, content
    )


@community_router.delete("/{slug}/avatar", summary="Убрать картинку сообщества")
async def delete_avatar(
    slug: str, service: CommunityServiceDep, token: VerifyAccessTokenDep
) -> CommunityProfile:
    return await service.remove_avatar(slug, UUID(token.payload.sub))


@community_router.get(
    "/{slug}/avatar",
    dependencies=[Depends(verify_access_token_dep)],
    summary="Картинка сообщества",
)
async def view_avatar(slug: str, service: CommunityServiceDep) -> Response:
    media_type, content = await service.avatar(slug)
    return Response(
        content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@community_router.get("/{slug}")
async def get_community(
    slug: str,
    service: CommunityServiceDep,
    token: VerifyAccessTokenDep,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> CommunityPage:
    return await service.read(slug, UUID(token.payload.sub), before, limit)


@community_router.get("/{slug}/members", summary="Подписчики сообщества")
async def get_members(
    slug: str,
    service: CommunityServiceDep,
    token: VerifyAccessTokenDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 12,
) -> CommunityMembers:
    return await service.members(slug, UUID(token.payload.sub), limit)


@community_router.put("/{slug}/subscription")
async def subscribe(
    slug: str, service: CommunityServiceDep, token: VerifyAccessTokenDep
) -> CommunityProfile:
    return await service.subscribe(slug, UUID(token.payload.sub), subscribed=True)


@community_router.delete("/{slug}/subscription")
async def unsubscribe(
    slug: str, service: CommunityServiceDep, token: VerifyAccessTokenDep
) -> CommunityProfile:
    return await service.subscribe(slug, UUID(token.payload.sub), subscribed=False)


@community_router.post("/{slug}/posts", status_code=status.HTTP_201_CREATED)
async def publish(
    slug: str,
    obj: PostCreate,
    service: CommunityServiceDep,
    token: VerifyAccessTokenDep,
) -> FeedPost:
    return await service.publish(slug, UUID(token.payload.sub), obj.content)


@community_router.post(
    "/{slug}/posts/photos",
    status_code=status.HTTP_201_CREATED,
    summary="Пост сообщества и картинки: форма, поля content и files",
)
async def publish_with_photos(
    slug: str,
    service: CommunityServiceDep,
    token: VerifyAccessTokenDep,
    files: Annotated[list[UploadFile], File()],
    content: Annotated[str, Form(max_length=4000)] = "",
) -> FeedPost:
    images = await read_post_images(files)
    return await service.publish(slug, UUID(token.payload.sub), content, images)
