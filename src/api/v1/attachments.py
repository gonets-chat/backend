"""Принимает вложения личных чатов и отдаёт их участникам переписки."""

from dataclasses import dataclass
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Query, Response, UploadFile, status
from pydantic import ValidationError

from api.dependencies import MessageServiceDep, ServicesFactoryDep, VerifyAccessTokenDep
from dto.e2e import E2EPayload
from dto.message import (
    AttachmentInfo,
    AttachmentMessageCreate,
    ForwardMessage,
    MessageEventData,
    MessageResponse,
    WSMessageCreatedEvent,
)
from dto.pagination import CursorParams, Page
from exc import AttachmentTooLargeError, InvalidAttachmentError
from socket_app.connection_manager import connection_manager

attachment_router = APIRouter(prefix="/chat", tags=["Chat"])
ATTACHMENT_LIMIT = 10 * 1024 * 1024
# Шифр файла длиннее самого файла на метку AES-GCM.
E2E_OVERHEAD = 16


class MediaParams(CursorParams):
    kind: Literal["photo", "file"] = "photo"


@dataclass(slots=True)
class AttachmentForm:
    file: UploadFile
    client_id: Annotated[UUID, Form()]
    text: Annotated[str, Form(max_length=4_000)] = ""
    reply_to_id: Annotated[UUID | None, Form()] = None
    # Зашифрованный файл: шифр сообщения (JSON) и тип файла, который сервер
    # по зашифрованным байтам не узнает. Имя файла — внутри шифра.
    e2e: Annotated[str | None, Form(max_length=40_000)] = None
    media_type: Annotated[str | None, Form()] = None


def read_encrypted(form: AttachmentForm, content: bytes) -> AttachmentInfo:
    if len(content) > ATTACHMENT_LIMIT + E2E_OVERHEAD:
        raise AttachmentTooLargeError
    try:
        return AttachmentInfo(
            name="Вложение", media_type=form.media_type, size=len(content)
        )
    except ValidationError as error:
        raise InvalidAttachmentError from error


async def read_attachment(file: UploadFile) -> tuple[AttachmentInfo, bytes]:
    content = await file.read(ATTACHMENT_LIMIT + 1)
    if len(content) > ATTACHMENT_LIMIT:
        raise AttachmentTooLargeError
    if content.startswith(b"\xff\xd8\xff"):
        media_type = "image/jpeg"
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        media_type = "image/png"
    elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        media_type = "image/webp"
    elif content.startswith(b"%PDF-"):
        media_type = "application/pdf"
    else:
        raise InvalidAttachmentError

    name = (file.filename or "Вложение").replace("\\", "/").rsplit("/", 1)[-1]
    safe_name = "".join(char for char in name if char.isprintable()).strip()[:200]
    return AttachmentInfo(
        name=safe_name or "Вложение", media_type=media_type, size=len(content)
    ), content


@attachment_router.post(
    "/{chat_id}/messages/attachment",
    status_code=status.HTTP_201_CREATED,
    summary="Отправить вложение",
)
async def send_attachment(
    chat_id: UUID,
    form: Annotated[AttachmentForm, Depends()],
    token: VerifyAccessTokenDep,
    services_factory: ServicesFactoryDep,
) -> MessageResponse:
    e2e = E2EPayload.model_validate_json(form.e2e) if form.e2e else None
    if e2e is None:
        info, content = await read_attachment(form.file)
    else:
        content = await form.file.read(ATTACHMENT_LIMIT + E2E_OVERHEAD + 1)
        info = read_encrypted(form, content)
    async with services_factory() as services:
        message = await services.message.create_attachment_message(
            AttachmentMessageCreate(
                chat_id=chat_id,
                client_id=form.client_id,
                text=form.text,
                reply_to_id=form.reply_to_id,
                e2e=e2e,
            ),
            UUID(token.payload.sub),
            info,
            content,
        )
        recipients = await services.chat.get_member_ids(chat_id)

    await connection_manager.send_to_users(
        recipients,
        WSMessageCreatedEvent(data=MessageEventData(message=message)).model_dump_json(),
    )
    return message


@attachment_router.post(
    "/{chat_id}/messages/forward",
    status_code=status.HTTP_201_CREATED,
    summary="Переслать сообщение в этот чат",
)
async def forward_message(
    chat_id: UUID,
    obj: ForwardMessage,
    token: VerifyAccessTokenDep,
    services_factory: ServicesFactoryDep,
) -> MessageResponse:
    async with services_factory() as services:
        message = await services.message.forward_message(
            chat_id, obj, UUID(token.payload.sub)
        )
        recipients = await services.chat.get_member_ids(chat_id)

    await connection_manager.send_to_users(
        recipients,
        WSMessageCreatedEvent(data=MessageEventData(message=message)).model_dump_json(),
    )
    return message


@attachment_router.get(
    "/{chat_id}/media",
    response_model=Page[MessageResponse],
    summary="Фото или файлы чата",
)
async def get_chat_media(
    chat_id: UUID,
    params: Annotated[MediaParams, Query()],
    service: MessageServiceDep,
    token: VerifyAccessTokenDep,
) -> Page[MessageResponse]:
    """Сообщения с вложениями, от старых к новым; `before` — листать назад."""
    return await service.get_chat_media(
        chat_id,
        UUID(token.payload.sub),
        photos=params.kind == "photo",
        params=CursorParams(
            limit=params.limit, before=params.before, after=params.after
        ),
    )


@attachment_router.get(
    "/{chat_id}/messages/{message_id}/attachment",
    summary="Открыть вложение сообщения",
)
async def view_attachment(
    chat_id: UUID,
    message_id: UUID,
    service: MessageServiceDep,
    token: VerifyAccessTokenDep,
) -> Response:
    info, content = await service.get_attachment(
        chat_id, message_id, UUID(token.payload.sub)
    )
    disposition = "inline" if info.media_type.startswith("image/") else "attachment"
    filename = quote(info.name, safe="")
    return Response(
        content,
        media_type=info.media_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
