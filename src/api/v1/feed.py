"""Открывает API ленты, комментариев и закладок."""

from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)

from api.dependencies import SessionDep, VerifyAccessTokenDep, verify_access_token_dep
from api.images import read_post_images
from dto.feed import (
    BookmarkState,
    CommentCount,
    CommentCreate,
    CommentCreated,
    CommentPage,
    FeedPage,
    FeedPost,
    PostCreate,
    PostReaction,
)
from infrastructure.repositories.post import PostRepository
from infrastructure.repositories.user import UserRepository
from logic.services.feed import FeedService

feed_router = APIRouter(tags=["Feed"])


def get_feed_service(session: SessionDep) -> FeedService:
    return FeedService(PostRepository(session), UserRepository(session))


FeedServiceDep = Annotated[FeedService, Depends(get_feed_service)]


@feed_router.get("/feed")
async def get_feed(
    service: FeedServiceDep,
    token: VerifyAccessTokenDep,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> FeedPage:
    return await service.read(UUID(token.payload.sub), before, limit)


@feed_router.post("/posts", status_code=status.HTTP_201_CREATED)
async def publish(
    obj: PostCreate, service: FeedServiceDep, token: VerifyAccessTokenDep
) -> FeedPost:
    return await service.publish(UUID(token.payload.sub), obj.content)


@feed_router.post(
    "/posts/photos",
    status_code=status.HTTP_201_CREATED,
    summary="Пост и картинки: форма, поля content и files",
)
async def publish_with_photos(
    service: FeedServiceDep,
    token: VerifyAccessTokenDep,
    files: Annotated[list[UploadFile], File()],
    content: Annotated[str, Form(max_length=4000)] = "",
) -> FeedPost:
    images = await read_post_images(files)
    return await service.publish(UUID(token.payload.sub), content, images=images)


@feed_router.get(
    "/posts/{post_id}/media/{media_id}",
    dependencies=[Depends(verify_access_token_dep)],
    summary="Картинка поста",
)
async def view_media(
    post_id: UUID, media_id: UUID, service: FeedServiceDep
) -> Response:
    content_type, content = await service.media(post_id, media_id)
    return Response(
        content,
        media_type=content_type,
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@feed_router.put("/posts/{post_id}/like")
async def like(
    post_id: UUID, service: FeedServiceDep, token: VerifyAccessTokenDep
) -> PostReaction:
    return await service.react(post_id, UUID(token.payload.sub), liked=True)


@feed_router.delete("/posts/{post_id}/like")
async def unlike(
    post_id: UUID, service: FeedServiceDep, token: VerifyAccessTokenDep
) -> PostReaction:
    return await service.react(post_id, UUID(token.payload.sub), liked=False)


@feed_router.get("/feed/saved")
async def get_saved_feed(
    service: FeedServiceDep,
    token: VerifyAccessTokenDep,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> FeedPage:
    return await service.read(UUID(token.payload.sub), before, limit, saved_only=True)


@feed_router.get("/feed/users/{user_id}", summary="Записи на странице человека")
async def get_user_posts(
    user_id: UUID,
    service: FeedServiceDep,
    token: VerifyAccessTokenDep,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 25,
) -> FeedPage:
    return await service.read(UUID(token.payload.sub), before, limit, author_id=user_id)


@feed_router.put("/posts/{post_id}/bookmark")
async def save_bookmark(
    post_id: UUID,
    service: FeedServiceDep,
    token: VerifyAccessTokenDep,
    legacy_owner: UUID | None = None,
) -> BookmarkState:
    viewer_id = UUID(token.payload.sub)
    if legacy_owner is not None and legacy_owner != viewer_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Сменился активный аккаунт.")
    return await service.bookmark(
        post_id, viewer_id, saved=True, legacy=legacy_owner is not None
    )


@feed_router.delete("/posts/{post_id}/bookmark")
async def remove_bookmark(
    post_id: UUID, service: FeedServiceDep, token: VerifyAccessTokenDep
) -> BookmarkState:
    return await service.bookmark(post_id, UUID(token.payload.sub), saved=False)


@feed_router.get(
    "/posts/{post_id}/comments", dependencies=[Depends(verify_access_token_dep)]
)
async def get_comments(
    post_id: UUID,
    service: FeedServiceDep,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> CommentPage:
    return await service.read_comments(post_id, before, limit)


@feed_router.post("/posts/{post_id}/comments", status_code=status.HTTP_201_CREATED)
async def add_comment(
    post_id: UUID,
    obj: CommentCreate,
    service: FeedServiceDep,
    token: VerifyAccessTokenDep,
) -> CommentCreated:
    return await service.add_comment(post_id, UUID(token.payload.sub), obj)


@feed_router.delete(
    "/posts/{post_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить запись (автор или владелец сообщества)",
)
async def delete_post(
    post_id: UUID, service: FeedServiceDep, token: VerifyAccessTokenDep
) -> None:
    await service.delete_post(post_id, UUID(token.payload.sub))


@feed_router.delete("/posts/{post_id}/comments/{comment_id}")
async def delete_comment(
    post_id: UUID,
    comment_id: UUID,
    service: FeedServiceDep,
    token: VerifyAccessTokenDep,
) -> CommentCount:
    return await service.delete_comment(post_id, comment_id, UUID(token.payload.sub))
