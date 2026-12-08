"""Сквозное шифрование: сервер хранит только шифр и следит за ключами участников."""

# ruff: noqa: S101

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from dto.e2e import E2EPayload
from dto.message import ForwardMessage, MessageCreate, MessageUpdateDTO
from exc import E2EMembersChangedError, E2ERequiredError
from infrastructure.models import Message
from infrastructure.repositories.message import MessageRepository
from logic.services.chat_access import ChatAccessService
from logic.services.message import MessageService


def cipher(*members: UUID) -> E2EPayload:
    return E2EPayload(
        epk="BPublicKey",
        iv="aXY",
        data="c2VjcmV0",
        keys=dict.fromkeys(members, "d3JhcA"),
    )


def service(members: set[UUID]) -> tuple[MessageService, AsyncMock, AsyncMock]:
    messages = AsyncMock(spec=MessageRepository)
    access = MagicMock(spec=ChatAccessService)
    access.require_chat_member = AsyncMock()
    access.require_message_author = AsyncMock()
    access.chat_member_repository = MagicMock()
    access.chat_member_repository.get_member_ids = AsyncMock(return_value=members)
    return MessageService(messages, access), messages, access


def stored(chat_id: UUID, sender: UUID, *, e2e: E2EPayload | None) -> Message:
    return Message(
        id=uuid4(),
        chat_id=chat_id,
        sender_id=sender,
        text="" if e2e else "привет",
        e2e=e2e.model_dump(mode="json") if e2e else None,
        is_read=False,
        created_at=datetime.now(UTC),
    )


def test_a_message_has_either_text_or_cipher() -> None:
    me = uuid4()
    with pytest.raises(ValidationError):
        MessageCreate(chat_id=uuid4(), text="открыто", e2e=cipher(me))
    with pytest.raises(ValidationError):
        MessageCreate(chat_id=uuid4())
    assert MessageCreate(chat_id=uuid4(), e2e=cipher(me)).text == ""


@pytest.mark.asyncio
async def test_the_key_must_go_to_every_member() -> None:
    me, friend = uuid4(), uuid4()
    svc, messages, _ = service({me, friend})
    with pytest.raises(E2EMembersChangedError):
        await svc.create_message_in_db(
            MessageCreate(chat_id=uuid4(), e2e=cipher(me)), me
        )
    messages.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_encrypted_message_is_stored_as_is() -> None:
    me, friend = uuid4(), uuid4()
    svc, messages, _ = service({me, friend})
    chat_id = uuid4()
    obj = MessageCreate(chat_id=chat_id, e2e=cipher(me, friend))
    messages.create.return_value = stored(chat_id, me, e2e=obj.e2e)
    result = await svc.create_message_in_db(obj, me)
    assert result.text == ""
    assert result.e2e == obj.e2e


@pytest.mark.asyncio
async def test_an_encrypted_message_is_not_edited_into_plain_text() -> None:
    me = uuid4()
    svc, messages, access = service({me})
    access.require_message_author.return_value = stored(uuid4(), me, e2e=cipher(me))
    with pytest.raises(E2ERequiredError):
        await svc.update_message(
            uuid4(), MessageUpdateDTO(message_id=uuid4(), text="открыто"), me
        )
    messages.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_encrypted_message_is_forwarded_only_in_cipher() -> None:
    me = uuid4()
    svc, messages, _ = service({me})
    messages.get_by_id.return_value = stored(uuid4(), me, e2e=cipher(me))
    with pytest.raises(E2ERequiredError):
        await svc.forward_message(
            uuid4(), ForwardMessage(message_id=uuid4(), client_id=uuid4()), me
        )
    messages.create.assert_not_awaited()
