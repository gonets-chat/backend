"""Проверяет права на действия с заявками и собирает списки друзей."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from dto.friends import (
    FriendPerson,
    FriendshipChange,
    FriendshipState,
    FriendsList,
    PeoplePage,
    PeopleSearch,
)
from dto.user import UserListItem
from enums import RelationStatus
from exc import FriendshipConflictError
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import User, UserRelation
from infrastructure.protocol import PresenceProvider
from infrastructure.repositories.relations import UserRelationRepository
from infrastructure.repositories.user import UserRepository


def friendship(viewer: UUID, relations: Sequence[UserRelation]) -> FriendshipState:
    if any(item.status is RelationStatus.BLOCKED for item in relations):
        return FriendshipState(status="unavailable")
    for item in relations:
        if item.status is RelationStatus.FRIEND:
            return FriendshipState(status="friend", relation_id=item.id)
    for item in relations:
        if item.status is RelationStatus.PENDING:
            return FriendshipState(
                status="outgoing" if item.user_id == viewer else "incoming",
                relation_id=item.id,
            )
    return FriendshipState()


@dataclass(slots=True)
class FriendsService:
    relations: UserRelationRepository
    users: UserRepository
    presence: PresenceProvider

    async def state(self, viewer: UUID, peer: UUID) -> FriendshipState:
        if viewer == peer:
            return FriendshipState(status="unavailable")
        if await self.users.get_by_id(peer) is None:
            raise UserNotFoundError(peer)
        return friendship(viewer, await self.relations.pair(viewer, peer))

    async def change(
        self, viewer: UUID, peer: UUID, change: FriendshipChange
    ) -> FriendshipState:
        if viewer == peer:
            raise FriendshipConflictError
        await self.relations.lock_pair(viewer, peer)
        if await self.users.get_by_id(peer) is None:
            raise UserNotFoundError(peer)
        relations = await self.relations.pair(viewer, peer)
        current = friendship(viewer, relations)
        if current.status == "unavailable":
            raise FriendshipConflictError
        if change.action == "request":
            if current.status != "none":
                return current
            await self.relations.remove(relations)
            created = await self.relations.request_friendship(viewer, peer)
            return friendship(viewer, [created])

        return await self._change_existing(viewer, relations, current, change)

    async def _change_existing(
        self,
        viewer: UUID,
        relations: Sequence[UserRelation],
        current: FriendshipState,
        change: FriendshipChange,
    ) -> FriendshipState:
        if current.status == "none" and change.action in {"cancel", "reject", "remove"}:
            return current
        if current.relation_id != change.relation_id or change.relation_id is None:
            raise FriendshipConflictError
        if change.action == "accept":
            if current.status == "incoming":
                relation = next(
                    item for item in relations if item.id == change.relation_id
                )
                await self.relations.accept(relation)
                return friendship(viewer, relations)
            if current.status == "friend":
                return current
        remove_action = {"friend": "remove", "outgoing": "cancel", "incoming": "reject"}
        if change.action == remove_action.get(current.status):
            await self.relations.remove(relations)
            return FriendshipState()
        raise FriendshipConflictError

    def _person(self, user: User, state: FriendshipState) -> FriendPerson:
        return FriendPerson(
            **UserListItem.model_validate(user).model_dump(),
            friendship=state,
            is_online=state.status == "friend" and self.presence.is_online(user.id),
        )

    async def list(self, viewer: UUID) -> FriendsList:
        people = {}
        relations = defaultdict(list)
        for relation, user in await self.relations.list_people(viewer):
            people[user.id] = user
            relations[user.id].append(relation)
        result = FriendsList(friends=[], incoming=[], outgoing=[])
        for user in people.values():
            state = friendship(viewer, relations[user.id])
            if state.status == "friend":
                result.friends.append(self._person(user, state))
            elif state.status == "incoming":
                result.incoming.append(self._person(user, state))
            elif state.status == "outgoing":
                result.outgoing.append(self._person(user, state))
        return result

    async def search(self, viewer: UUID, search: PeopleSearch) -> PeoplePage:
        users = await self.users.search_people(viewer, search)
        page = users[: search.limit]
        relations = defaultdict(list)
        for relation, user in await self.relations.list_people(
            viewer, [user.id for user in page]
        ):
            relations[user.id].append(relation)
        return PeoplePage(
            items=[
                self._person(user, friendship(viewer, relations[user.id]))
                for user in page
            ],
            next_after=page[-1].id if len(users) > search.limit else None,
        )
