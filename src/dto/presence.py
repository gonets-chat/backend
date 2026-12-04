"""Описывает серверное WebSocket-событие изменения присутствия пользователя."""

from datetime import datetime
from uuid import UUID

from dto.base import DTOBase, WSServerEvent
from enums import WSEventType


class PresenceEventData(DTOBase):
    user_id: UUID
    is_online: bool
    last_seen_at: datetime | None = None


class WSPresenceEvent(WSServerEvent[PresenceEventData]):
    type: WSEventType = WSEventType.PRESENCE_UPDATED
