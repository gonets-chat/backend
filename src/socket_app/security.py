"""Проверяет право клиента на WebSocket-соединение: Origin и access-токен.

Чужой Origin отклоняется до accept (1008): переподключаться бессмысленно.
Ошибка токена закрывает соединение уже после accept с кодом 4401 — только так
браузер увидит код и сможет обновить токен и переподключиться.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, WebSocket, WebSocketException, status

from config import settings
from exc import AccessTokenNotFoundError, InvalidTokenError, TokenExpiredError
from infrastructure.database import get_read_session
from infrastructure.repositories.user_session import UserSessionRepository
from tokens import AccessToken, verify_access_token

AUTH_FAILED_CLOSE_CODE = 4401


def require_allowed_origin(websocket: WebSocket) -> None:
    origin = websocket.headers.get("origin")
    if origin is None or origin not in settings.WS_ALLOWED_ORIGINS:
        raise WebSocketException(
            code=status.WS_1008_POLICY_VIOLATION,
            reason="WebSocket origin is not allowed.",
        )


def _verify_cookie_token(token: str | None) -> AccessToken:
    if token is None:
        raise AccessTokenNotFoundError

    return verify_access_token(token)


type CheckAccessSession = Callable[[AccessToken], Awaitable[bool]]


def get_check_access_session() -> CheckAccessSession:
    return is_access_session_active


async def is_access_session_active(access: AccessToken) -> bool:
    payload = access.payload
    if payload.sid is None:
        return False
    async with get_read_session() as session:
        return await UserSessionRepository(session).active(
            payload.sid, UUID(payload.sub)
        )


AccessSessionCheckDep = Annotated[CheckAccessSession, Depends(get_check_access_session)]


async def authenticate_websocket(
    websocket: WebSocket, check_session: CheckAccessSession
) -> AccessToken | None:
    """Возвращает токен; None — соединение уже закрыто с кодом 4401."""
    try:
        access = _verify_cookie_token(websocket.cookies.get("access_token"))
    except (AccessTokenNotFoundError, TokenExpiredError, InvalidTokenError) as exc:
        message = exc.message
    else:
        if await check_session(access):
            return access
        message = InvalidTokenError().message

    await websocket.accept()
    await websocket.close(code=AUTH_FAILED_CLOSE_CODE, reason=message)
    return None
