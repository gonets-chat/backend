"""Валидирует входящие WebSocket-команды и описывает безопасные ошибки."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from dto.base import DTOBase, WSClientCommand, WSServerEvent
from dto.message import (
    ChatReadData,
    ChatTypingData,
    MessageCreate,
    MessageDeleteData,
    MessageUpdateDTO,
)
from enums import WSCommandType, WSEventType


class MessageSendCommand(WSClientCommand[MessageCreate]):
    type: Literal[WSCommandType.MESSAGE_SEND] = WSCommandType.MESSAGE_SEND


class MessageUpdateCommand(WSClientCommand[MessageUpdateDTO]):
    type: Literal[WSCommandType.MESSAGE_UPDATE] = WSCommandType.MESSAGE_UPDATE


class MessageDeleteCommand(WSClientCommand[MessageDeleteData]):
    type: Literal[WSCommandType.MESSAGE_DELETE] = WSCommandType.MESSAGE_DELETE


class ChatReadCommand(WSClientCommand[ChatReadData]):
    type: Literal[WSCommandType.CHAT_READ] = WSCommandType.CHAT_READ


class ChatTypingCommand(WSClientCommand[ChatTypingData]):
    type: Literal[WSCommandType.CHAT_TYPING] = WSCommandType.CHAT_TYPING


type WSCommand = Annotated[
    MessageSendCommand
    | MessageUpdateCommand
    | MessageDeleteCommand
    | ChatReadCommand
    | ChatTypingCommand,
    Field(discriminator="type"),
]


WS_COMMAND_ADAPTER = TypeAdapter(WSCommand)


type WSCommandErrorCode = Literal[
    "invalid_command",
    "permission_denied",
    "not_found",
    "bad_request",
    "internal_error",
    "rate_limited",
    # Состав чата сменился: браузер берёт свежие ключи и шифрует заново.
    "keys_changed",
]


class WSCommandErrorData(DTOBase):
    code: WSCommandErrorCode
    message: str


class WSCommandError(WSServerEvent[WSCommandErrorData]):
    type: WSEventType = WSEventType.COMMAND_ERROR
