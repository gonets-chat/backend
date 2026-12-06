"""Services behind the profile window, a person's wall and community subscribers."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from dto.pagination import CursorParams, Page
from exc import ChatAccessDeniedError
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import Public, User
from infrastructure.repositories.community import CommunityRepository
from infrastructure.repositories.post import PostRepository
from infrastructure.repositories.user import UserRepository
from logic.services.community import CommunityService
from logic.services.feed import FeedService
from logic.services.message import MessageService


def person(name: str) -> User:
    return User(
        id=uuid4(),
        username=name,
        first_name=name.title(),
        second_name="Test",
        email=f"{name}@example.com",
    )


@pytest.mark.asyncio
async def test_members_lists_subscribers_and_friends_among_them() -> None:
    communities = AsyncMock(spec=CommunityRepository)
    public = Public(id=uuid4(), slug="memes", name="Memes", owner_id=uuid4())
    anna, max_ = person("anna"), person("max")
    communities.public_by_slug.return_value = public
    communities.members.side_effect = [([anna, max_], 7), ([anna], 1)]
    service = CommunityService(communities, AsyncMock(spec=FeedService))
    viewer = uuid4()

    result = await service.members("memes", viewer, 12)

    assert [member.username for member in result.members] == ["anna", "max"]
    assert result.total == 7
    assert [friend.username for friend in result.friends] == ["anna"]
    assert result.friends_total == 1
    communities.members.assert_any_await(public.id, 12, friends_of=viewer)


@pytest.mark.asyncio
async def test_wall_of_unknown_person_is_not_found() -> None:
    users = AsyncMock(spec=UserRepository)
    viewer = person("viewer")
    users.get_by_id.side_effect = [viewer, None]
    posts = AsyncMock(spec=PostRepository)
    service = FeedService(posts, users)

    with pytest.raises(UserNotFoundError):
        await service.read(viewer.id, None, 25, author_id=uuid4())
    posts.feed.assert_not_awaited()


@pytest.mark.asyncio
async def test_wall_reads_only_that_authors_posts() -> None:
    users = AsyncMock(spec=UserRepository)
    viewer, author = person("viewer"), person("author")
    users.get_by_id.side_effect = [viewer, author]
    posts = AsyncMock(spec=PostRepository)
    posts.feed.return_value = []
    service = FeedService(posts, users)

    page = await service.read(viewer.id, None, 25, author_id=author.id)

    assert page.items == []
    assert posts.feed.await_args.kwargs["author_id"] == author.id


@pytest.mark.asyncio
async def test_chat_media_is_only_for_members() -> None:
    access = AsyncMock()
    access.require_chat_member.side_effect = ChatAccessDeniedError(
        chat_id=uuid4(), user_id=uuid4()
    )
    messages = AsyncMock()
    service = MessageService(messages, access)

    with pytest.raises(ChatAccessDeniedError):
        await service.get_chat_media(
            uuid4(), uuid4(), photos=True, params=CursorParams()
        )
    messages.get_media_page.assert_not_awaited()


@pytest.mark.asyncio
async def test_chat_media_returns_the_page_for_members() -> None:
    messages = AsyncMock()
    messages.get_media_page.return_value = Page(items=[], has_more=False)
    service = MessageService(messages, AsyncMock())

    page = await service.get_chat_media(
        uuid4(), uuid4(), photos=False, params=CursorParams(limit=30)
    )

    assert page.items == []
    assert messages.get_media_page.await_args.kwargs["photos"] is False
