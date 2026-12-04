from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from dto.friends import FriendshipChange
from enums import RelationStatus
from exc import FriendshipConflictError
from infrastructure.models import UserRelation
from infrastructure.repositories.relations import UserRelationRepository
from infrastructure.repositories.user import UserRepository
from logic.services.friends import FriendsService


@pytest.fixture
def relations() -> AsyncMock:
    return AsyncMock(spec=UserRelationRepository)


@pytest.fixture
def service(relations: AsyncMock) -> FriendsService:
    return FriendsService(relations, AsyncMock(spec=UserRepository), Mock())


@pytest.mark.asyncio
async def test_crossed_request_preserves_original_sender(
    service: FriendsService, relations: AsyncMock
) -> None:
    sender, recipient = uuid4(), uuid4()
    pending = UserRelation(
        id=uuid4(),
        user_id=sender,
        target_user_id=recipient,
        status=RelationStatus.PENDING,
    )
    relations.pair.return_value = [pending]

    result = await service.change(recipient, sender, FriendshipChange(action="request"))

    assert result.status == "incoming"
    assert result.relation_id == pending.id
    relations.request_friendship.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stale", [True, False])
async def test_only_recipient_can_accept_current_request(
    service: FriendsService, relations: AsyncMock, *, stale: bool
) -> None:
    sender, recipient = uuid4(), uuid4()
    pending = UserRelation(
        id=uuid4(),
        user_id=sender,
        target_user_id=recipient,
        status=RelationStatus.PENDING,
    )
    relations.pair.return_value = [pending]

    actor, peer = (recipient, sender) if stale else (sender, recipient)
    accept = FriendshipChange(
        action="accept", relation_id=uuid4() if stale else pending.id
    )
    with pytest.raises(FriendshipConflictError):
        await service.change(actor, peer, accept)

    relations.accept.assert_not_awaited()
