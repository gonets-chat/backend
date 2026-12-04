"""Обрабатывает отправку, прочтение, изменение и удаление сообщений."""

from uuid import UUID

from dto.message import (
    ChatReadData,
    ChatReadEventData,
    ChatTypingData,
    ChatTypingEventData,
    MessageCreate,
    MessageDeleteData,
    MessageDeletedData,
    MessageEventData,
    MessageUpdateDTO,
    WSChatReadEvent,
    WSChatTypingEvent,
    WSMessageCreatedEvent,
    WSMessageDeletedEvent,
    WSMessageUpdatedEvent,
)
from logic.events.abc import BaseEvent, Delivery
from types_alias import Services


class ChatRead(BaseEvent[ChatReadData]):
    async def execute(
        self, services: Services, sender_id: UUID, data: ChatReadData
    ) -> Delivery:
        changed = await services.message.mark_chat_read(
            data.chat_id, sender_id, data.through_id
        )
        # Группа читается лично: событие нужно только самому читателю.
        recipients = (
            (
                {sender_id}
                if await services.chat.is_group(data.chat_id)
                else await services.chat.get_member_ids(data.chat_id)
            )
            if changed
            else set()
        )
        return Delivery(
            recipient_ids=recipients,
            payload=WSChatReadEvent(
                data=ChatReadEventData(
                    chat_id=data.chat_id,
                    through_id=data.through_id,
                    reader_id=sender_id,
                )
            ).model_dump_json(),
        )


class ChatTyping(BaseEvent[ChatTypingData]):
    """Сообщает остальным участникам, что человек печатает; ничего не сохраняется."""

    async def execute(
        self, services: Services, sender_id: UUID, data: ChatTypingData
    ) -> Delivery:
        members = await services.chat.get_member_ids(data.chat_id)
        return Delivery(
            recipient_ids=members - {sender_id} if sender_id in members else set(),
            payload=WSChatTypingEvent(
                data=ChatTypingEventData(chat_id=data.chat_id, user_id=sender_id)
            ).model_dump_json(),
        )


class MessageSend(BaseEvent[MessageCreate]):
    async def execute(
        self,
        services: Services,
        sender_id: UUID,
        data: MessageCreate,
    ) -> Delivery:
        message = await services.message.create_message_in_db(
            obj=data,
            sender_id=sender_id,
        )
        return Delivery(
            recipient_ids=await services.chat.get_member_ids(message.chat_id),
            payload=WSMessageCreatedEvent(
                data=MessageEventData(message=message),
            ).model_dump_json(),
        )


class MessageUpdate(BaseEvent[MessageUpdateDTO]):
    async def execute(
        self,
        services: Services,
        sender_id: UUID,
        data: MessageUpdateDTO,
    ) -> Delivery:
        message = await services.message.update_message(
            message_id=data.message_id,
            obj_in=data,
            user_id=sender_id,
        )
        return Delivery(
            recipient_ids=await services.chat.get_member_ids(message.chat_id),
            payload=WSMessageUpdatedEvent(
                data=MessageEventData(message=message),
            ).model_dump_json(),
        )


class MessageDelete(BaseEvent[MessageDeleteData]):
    async def execute(
        self,
        services: Services,
        sender_id: UUID,
        data: MessageDeleteData,
    ) -> Delivery:
        message = await services.message.delete_message(
            message_id=data.message_id,
            user_id=sender_id,
        )
        return Delivery(
            recipient_ids=await services.chat.get_member_ids(message.chat_id),
            payload=WSMessageDeletedEvent(
                data=MessageDeletedData(
                    message_id=message.id,
                    chat_id=message.chat_id,
                ),
            ).model_dump_json(),
        )
