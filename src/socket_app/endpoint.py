"""Принимает, проверяет и маршрутизирует WebSocket-соединения приложения."""

from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError

from api.dependencies import RateLimiterDep, ServicesFactoryDep
from config import settings
from dto.websocket import WSCommandError
from infrastructure.rate_limit import RateLimiter
from logic.events.abc import Delivery
from logic.events.manager import INTERNAL_ERROR_MESSAGE, EventsManager, command_error
from socket_app.connection_manager import connection_manager
from socket_app.presence_manager import presence_manager
from socket_app.security import (
    AccessSessionCheckDep,
    authenticate_websocket,
    require_allowed_origin,
)
from socket_app.transport import receive_command

websocket_router = APIRouter(tags=["WebSockets"])


@websocket_router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    services_factory: ServicesFactoryDep,
    check_session: AccessSessionCheckDep,
    limiter: RateLimiterDep,
) -> None:
    require_allowed_origin(websocket)
    access_token = await authenticate_websocket(websocket, check_session)
    if access_token is None:
        return

    user_id = UUID(access_token.payload.sub)
    websocket.state.session_id = access_token.payload.sid
    event_manager = EventsManager(services_factory=services_factory)

    was_online = connection_manager.is_online(user_id)
    is_connected = await connection_manager.connect(
        user_id=user_id, websocket=websocket
    )
    if not is_connected:
        return

    try:
        if not was_online:
            await presence_manager.connected(
                user_id=user_id,
                services_factory=services_factory,
            )

        while (
            raw_text := await receive_command(websocket, access_token, check_session)
        ) is not None:
            result = await _handle_command(event_manager, limiter, user_id, raw_text)

            if isinstance(result, WSCommandError):
                await websocket.send_text(result.model_dump_json())
                continue

            await connection_manager.send_to_users(
                result.recipient_ids,
                result.payload,
            )
    except WebSocketDisconnect:
        pass
    finally:
        became_offline = await connection_manager.disconnect(
            user_id=user_id,
            socket=websocket,
        )
        if became_offline:
            presence_manager.disconnected(
                user_id=user_id,
                services_factory=services_factory,
            )


async def _handle_command(
    manager: EventsManager, limiter: RateLimiter, user_id: UUID, raw_text: str
) -> Delivery | WSCommandError:
    try:
        wait = await limiter.consume(
            "ws-command", str(user_id), limit=settings.WS_COMMANDS_PER_WINDOW, window=10
        )
    except RedisError:
        return command_error("internal_error", INTERNAL_ERROR_MESSAGE)
    if wait:
        return command_error(
            "rate_limited", f"Слишком много действий. Повторите через {wait} сек."
        )
    return await manager.handle(sender_id=user_id, raw_json=raw_text)
