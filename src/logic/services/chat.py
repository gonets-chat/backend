"""Управляет чатами и формирует сводку для участника."""

from dataclasses import dataclass
from uuid import UUID

from dto.chat import (
    GROUP_LIMIT,
    CreateDirectChat,
    CreateGroupChat,
    ResponseDirectChat,
    ResponseGroupChat,
    UpdateGroupChat,
)
from dto.message import MessageResponse
from enums import ChatRole, ChatType
from exc import (
    ChatAccessDeniedError,
    ChatNotFoundError,
    DirectChatSelfError,
    GroupTooLargeError,
)
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import Chat
from infrastructure.protocol import PresenceProvider
from infrastructure.repositories.chat_member import ChatMemberRepository
from infrastructure.repositories.direct_chat import DirectChatRepository
from infrastructure.repositories.group_chat import GroupChatRepository
from infrastructure.repositories.message import MessageRepository
from infrastructure.repositories.user import UserRepository
from logic.services.chat_access import ChatAccessService


@dataclass(slots=True)
class ChatService:
    direct_chat_repository: DirectChatRepository
    group_chat_repository: GroupChatRepository
    chat_member_repository: ChatMemberRepository
    message_repository: MessageRepository
    user_repository: UserRepository
    access_service: ChatAccessService
    presence_provider: PresenceProvider

    def _with_presence[ChatResponse: (ResponseDirectChat, ResponseGroupChat)](
        self, response: ChatResponse
    ) -> ChatResponse:
        members = [
            member.model_copy(
                update={
                    "is_online": self.presence_provider.is_online(member.user_id),
                }
            )
            for member in response.members
        ]
        return response.model_copy(update={"members": members})

    async def _with_last_messages[ChatT: (ResponseDirectChat, ResponseGroupChat)](
        self, responses: list[ChatT]
    ) -> list[ChatT]:
        last_messages = await self.message_repository.get_last_by_chat_ids(
            [response.id for response in responses]
        )
        return [
            response.model_copy(
                update={"last_message": MessageResponse.model_validate(message)}
            )
            if (message := last_messages.get(response.id)) is not None
            else response
            for response in responses
        ]

    async def _prepare[ChatResponse: (ResponseDirectChat, ResponseGroupChat)](
        self, response: ChatResponse
    ) -> ChatResponse:
        [prepared] = await self._with_last_messages([self._with_presence(response)])
        return prepared

    # --- Direct Chat ---

    async def get_or_create_direct_chat(
        self, chat: CreateDirectChat, owner_id: str
    ) -> ResponseDirectChat:
        owner_uuid = UUID(owner_id)
        if chat.received_id == owner_uuid:
            raise DirectChatSelfError(user_id=owner_uuid)

        if not await self.user_repository.exists(chat.received_id):
            raise UserNotFoundError(chat.received_id)

        await self.direct_chat_repository.lock_members_pair(
            user_id=owner_uuid,
            received_id=chat.received_id,
        )
        existing = await self.direct_chat_repository.get_by_members(
            user_id=owner_uuid,
            received_id=chat.received_id,
        )
        if existing is not None:
            return await self._prepare(ResponseDirectChat.model_validate(existing))

        created = await self.direct_chat_repository.create(obj=chat, owner_id=owner_id)
        response = ResponseDirectChat.model_validate(created)
        return self._with_presence(response)

    # --- Group Chat ---

    async def create_group_chat(
        self, chat: CreateGroupChat, owner_id: str
    ) -> ResponseGroupChat:
        member_ids = list(dict.fromkeys(chat.member_ids))
        known = await self.user_repository.existing_ids(member_ids)
        for member_id in member_ids:
            if member_id not in known:
                raise UserNotFoundError(user_id=member_id)
        chat = chat.model_copy(update={"member_ids": member_ids})
        created = await self.group_chat_repository.create(obj=chat, owner_id=owner_id)
        response = ResponseGroupChat.model_validate(created)
        return self._with_presence(response)

    async def update_group_chat(
        self,
        chat_id: UUID,
        obj_in: UpdateGroupChat,
        user_id: UUID,
    ) -> ResponseGroupChat:
        chat = await self.group_chat_repository.get_by_id(chat_id)
        if chat is None or chat.type != ChatType.GROUP:
            raise ChatNotFoundError(chat_id=chat_id)

        await self.access_service.require_chat_role(
            chat_id=chat_id,
            user_id=user_id,
            allowed_roles={ChatRole.ADMIN, ChatRole.OWNER},
        )
        updated = await self.group_chat_repository.update(obj_id=chat_id, obj_in=obj_in)
        if updated is None:
            raise ChatNotFoundError(chat_id=chat_id)

        return await self._prepare(ResponseGroupChat.model_validate(updated))

    async def _group(self, chat_id: UUID) -> Chat:
        chat = await self.group_chat_repository.get_by_id(chat_id)
        if chat is None or chat.type != ChatType.GROUP:
            raise ChatNotFoundError(chat_id=chat_id)
        return chat

    async def add_group_members(
        self, chat_id: UUID, actor_id: UUID, user_ids: list[UUID]
    ) -> ResponseGroupChat:
        chat = await self._group(chat_id)
        await self.access_service.require_chat_role(
            chat_id=chat_id,
            user_id=actor_id,
            allowed_roles={ChatRole.ADMIN, ChatRole.OWNER},
        )
        present = {member.user_id for member in chat.members}
        new = [user_id for user_id in dict.fromkeys(user_ids) if user_id not in present]
        if len(present) + len(new) > GROUP_LIMIT:
            raise GroupTooLargeError
        known = await self.user_repository.existing_ids(new)
        for user_id in new:
            if user_id not in known:
                raise UserNotFoundError(user_id=user_id)
        last = (await self.message_repository.get_last_by_chat_ids([chat_id])).get(
            chat_id
        )
        await self.group_chat_repository.add_members(
            chat_id, new, last.id if last else None
        )
        return await self._prepare(
            ResponseGroupChat.model_validate(await self._group(chat_id))
        )

    async def remove_group_member(
        self, chat_id: UUID, actor_id: UUID, target_id: UUID
    ) -> ResponseGroupChat | None:
        """Исключить участника или выйти; None, если группа опустела."""
        chat = await self._group(chat_id)
        actor = await self.access_service.require_chat_member(chat_id, actor_id)
        target = next((m for m in chat.members if m.user_id == target_id), None)
        if target is None:
            raise UserNotFoundError(user_id=target_id)

        if actor_id == target_id:
            rest = [m for m in chat.members if m.user_id != actor_id]
            if not rest:
                await self.group_chat_repository.delete(obj_id=chat_id)
                return None
            if target.role == ChatRole.OWNER:
                # Группу наследует администратор, иначе самый давний участник.
                heir = min(rest, key=lambda m: (m.role != ChatRole.ADMIN, m.created_at))
                await self.group_chat_repository.set_owner(chat_id, heir.user_id)
        elif actor.role == ChatRole.OWNER or (
            actor.role == ChatRole.ADMIN and target.role == ChatRole.MEMBER
        ):
            pass
        else:
            raise ChatAccessDeniedError(user_id=actor_id, chat_id=chat_id)

        await self.group_chat_repository.remove_member(chat_id, target_id)
        return await self._prepare(
            ResponseGroupChat.model_validate(await self._group(chat_id))
        )

    async def delete_group_chat(self, chat_id: UUID, user_id: UUID) -> None:
        chat = await self.group_chat_repository.get_by_id(chat_id)
        if chat is None or chat.type != ChatType.GROUP:
            raise ChatNotFoundError(chat_id=chat_id)

        await self.access_service.require_chat_role(
            chat_id=chat_id,
            user_id=user_id,
            allowed_roles={ChatRole.OWNER},
        )
        deleted = await self.group_chat_repository.delete(obj_id=chat_id)
        if not deleted:
            raise ChatNotFoundError(chat_id=chat_id)

    async def get_chat(self, chat_id: UUID) -> ResponseGroupChat:
        chat = await self.group_chat_repository.get_by_id(chat_id)

        if not chat:
            raise ChatNotFoundError(chat_id=chat_id)

        return await self._prepare(ResponseGroupChat.model_validate(chat))

    async def get_all_chats(
        self, user_id: UUID
    ) -> list[ResponseGroupChat] | list[None]:
        group_chats = await self.group_chat_repository.get_all_chats_by_user_id(user_id)
        if not group_chats:
            return []
        responses = await self._with_last_messages(
            [
                self._with_presence(ResponseGroupChat.model_validate(chat))
                for chat in group_chats
            ]
        )
        unread = await self.message_repository.get_unread_counts(
            [chat.id for chat in responses if chat.type == ChatType.DIRECT], user_id
        )
        unread |= await self.message_repository.get_group_unread_counts(
            [chat.id for chat in responses if chat.type == ChatType.GROUP], user_id
        )
        return [
            chat.model_copy(
                update={
                    "unread_count": unread.get(chat.id, 0),
                    "current_user_id": user_id,
                }
            )
            for chat in responses
        ]

    async def is_group(self, chat_id: UUID) -> bool:
        chat = await self.access_service.chat_repository.get_by_id(chat_id)
        return chat is not None and chat.type == ChatType.GROUP

    async def get_member_ids(self, chat_id: UUID) -> set[UUID]:
        return await self.chat_member_repository.get_member_ids(chat_id)

    async def get_presence_recipient_ids(self, user_id: UUID) -> set[UUID]:
        return await self.chat_member_repository.get_presence_recipient_ids(user_id)
