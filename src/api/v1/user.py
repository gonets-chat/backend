"""Открывает регистрацию, каталог и профили пользователей."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status
from redis.exceptions import RedisError

from api.dependencies import (
    AuthServiceDep,
    RateLimiterDep,
    UserServiceDep,
    VerifyAccessTokenDep,
    verify_access_token_dep,
)
from dto.user import (
    AccountResponse,
    EmailChange,
    PasswordChange,
    ProfileUpdate,
    UserCreate,
    UserListItem,
    UserResponse,
)
from exc import AttachmentTooLargeError, InvalidAttachmentError

AVATAR_LIMIT = 3 * 1024 * 1024

user_router = APIRouter(prefix="/users", tags=["Users"])


@user_router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация нового пользователя",
)
async def register_user(
    user_data: UserCreate,
    user_service: UserServiceDep,
) -> UserResponse:
    """Зарегистрировать пользователя."""
    return await user_service.register_user(user_data)


@user_router.get(
    "",
    response_model=list[UserListItem],
    status_code=status.HTTP_200_OK,
    summary="Получить пользователей для поиска друзей",
)
async def get_all_users(
    user_service: UserServiceDep,
    token: VerifyAccessTokenDep,
) -> list[UserListItem]:
    """Вернуть только публичные данные пользователей без email и пароля."""
    return await user_service.get_all_users(UUID(token.payload.sub))


@user_router.get("/me")
async def get_current_profile(
    user_service: UserServiceDep, token: VerifyAccessTokenDep
) -> UserListItem:
    return await user_service.get_public_profile(UUID(token.payload.sub))


async def _limit_password_attempts(limiter: RateLimiterDep, user_id: UUID) -> None:
    """Текущий пароль можно угадывать только по пять раз в минуту."""
    try:
        wait = await limiter.consume(
            "account-password", str(user_id), limit=5, window=60
        )
    except RedisError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Сервис временно недоступен."
        ) from exc
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Слишком много попыток. Повторите позже.",
            headers={"Retry-After": str(wait)},
        )


@user_router.patch("/me", summary="Изменить свой профиль")
async def update_profile(
    data: ProfileUpdate, user_service: UserServiceDep, token: VerifyAccessTokenDep
) -> UserListItem:
    return await user_service.update_profile(UUID(token.payload.sub), data)


@user_router.get("/me/account", summary="Данные входа текущего пользователя")
async def get_account(
    user_service: UserServiceDep, token: VerifyAccessTokenDep
) -> AccountResponse:
    return await user_service.get_account(UUID(token.payload.sub))


@user_router.put("/me/email", summary="Сменить почту")
async def change_email(
    data: EmailChange,
    user_service: UserServiceDep,
    token: VerifyAccessTokenDep,
    limiter: RateLimiterDep,
) -> AccountResponse:
    user_id = UUID(token.payload.sub)
    await _limit_password_attempts(limiter, user_id)
    return await user_service.change_email(user_id, data)


@user_router.put(
    "/me/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Сменить пароль",
)
async def change_password(
    data: PasswordChange,
    user_service: UserServiceDep,
    auth_service: AuthServiceDep,
    token: VerifyAccessTokenDep,
    limiter: RateLimiterDep,
) -> None:
    user_id = UUID(token.payload.sub)
    await _limit_password_attempts(limiter, user_id)
    await user_service.change_password(user_id, data)
    # Старым паролем могли войти другие: закрываем остальные сессии.
    await auth_service.revoke_other_sessions(user_id, token.payload.sid)


def _image_type(content: bytes) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    raise InvalidAttachmentError


@user_router.post("/me/avatar", summary="Загрузить свой аватар")
async def upload_avatar(
    file: UploadFile, user_service: UserServiceDep, token: VerifyAccessTokenDep
) -> UserListItem:
    content = await file.read(AVATAR_LIMIT + 1)
    if len(content) > AVATAR_LIMIT:
        raise AttachmentTooLargeError
    return await user_service.change_avatar(
        UUID(token.payload.sub), _image_type(content), content
    )


@user_router.delete("/me/avatar", summary="Убрать свой аватар")
async def delete_avatar(
    user_service: UserServiceDep, token: VerifyAccessTokenDep
) -> UserListItem:
    return await user_service.remove_avatar(UUID(token.payload.sub))


@user_router.get(
    "/{user_id}/avatar",
    dependencies=[Depends(verify_access_token_dep)],
    summary="Картинка аватара",
)
async def view_avatar(user_id: UUID, user_service: UserServiceDep) -> Response:
    media_type, content = await user_service.get_avatar(user_id)
    return Response(
        content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@user_router.get("/{user_id}", dependencies=[Depends(verify_access_token_dep)])
async def get_profile(user_id: UUID, user_service: UserServiceDep) -> UserListItem:
    return await user_service.get_public_profile(user_id)
