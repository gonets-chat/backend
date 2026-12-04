"""Читает WebSocket-кадры: транспортные ограничения, heartbeat и срок жизни токена.

Heartbeat: клиент шлёт текстовый кадр `ping` (~каждые 25 с), сервер отвечает `pong`.
Нет ни одного кадра дольше WS_IDLE_TIMEOUT_SECONDS — соединение потеряно (4408).
Истёк access-токен, с которым открыто соединение, — закрытие 4401.
"""

import asyncio
import time

from fastapi import WebSocket, status

from config import settings
from socket_app.security import AUTH_FAILED_CLOSE_CODE, CheckAccessSession
from tokens import AccessToken

PING = "ping"
PONG = "pong"
IDLE_TIMEOUT_CLOSE_CODE = 4408


async def receive_command(
    websocket: WebSocket, access_token: AccessToken, check_session: CheckAccessSession
) -> str | None:
    """Следующая команда клиента; None — соединение закрыто."""
    token_expires_at = access_token.payload.exp
    while True:
        seconds_left = token_expires_at - time.time()
        if seconds_left <= 0:
            await websocket.close(
                code=AUTH_FAILED_CLOSE_CODE,
                reason="Access token has expired.",
            )
            return None

        try:
            async with asyncio.timeout(
                min(settings.WS_IDLE_TIMEOUT_SECONDS, seconds_left)
            ):
                frame = await websocket.receive()
        except TimeoutError:
            if time.time() >= token_expires_at:
                continue
            await websocket.close(
                code=IDLE_TIMEOUT_CLOSE_CODE,
                reason="Heartbeat timeout.",
            )
            return None

        if frame["type"] == "websocket.disconnect":
            return None

        raw_text = frame.get("text")
        invalid_frame = _invalid_frame(raw_text)
        if invalid_frame:
            code, reason = invalid_frame
            await websocket.close(code=code, reason=reason)
            return None

        if not await check_session(access_token):
            await websocket.close(code=AUTH_FAILED_CLOSE_CODE, reason="Session ended.")
            return None

        if raw_text == PING:
            await websocket.send_text(PONG)
            continue

        return raw_text


def _invalid_frame(text: str | None) -> tuple[int, str] | None:
    if text is None:
        return status.WS_1003_UNSUPPORTED_DATA, "Only text JSON frames are supported."
    if len(text.encode("utf-8")) > settings.MAX_WS_PAYLOAD_BYTES:
        return status.WS_1009_MESSAGE_TOO_BIG, "WebSocket message is too large."
    return None
