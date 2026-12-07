# ruff: noqa: S101, RUF001
"""Creating and editing communities: who may, a taken address, the owner alone edits."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from dto.community import CommunityCreate, CommunityUpdate
from exc import (
    CommunityCreateForbiddenError,
    CommunityNotFoundError,
    CommunityPermissionError,
    CommunitySlugTakenError,
)
from infrastructure.models import Public, User
from infrastructure.repositories.community import CommunityRepository
from logic.services.community import CommunityService

NEW = CommunityCreate(slug="Kino-Club", name=" Киноклуб ", description="О фильмах")


def person(*, is_test: bool = False, is_admin: bool = False) -> User:
    return User(
        id=uuid4(),
        username="someone",
        first_name="Имя",
        second_name="Фамилия",
        email="someone@example.com",
        is_test=is_test,
        is_admin=is_admin,
    )


def service_for(
    user: User, created: Public | None
) -> tuple[CommunityService, AsyncMock]:
    communities = AsyncMock(spec=CommunityRepository)
    communities.create.return_value = created
    communities.subscription.return_value = (1, True)
    feed = MagicMock()
    feed.users.get_by_id = AsyncMock(return_value=user)
    return CommunityService(communities, feed), communities


def public(owner: User) -> Public:
    return Public(id=uuid4(), owner_id=owner.id, slug="kino-club", name="Киноклуб")


def test_address_is_lowered_and_names_trimmed() -> None:
    assert NEW.slug == "kino-club"
    assert NEW.name == "Киноклуб"


@pytest.mark.parametrize(
    "slug", ["ab", "-kino", "kino-", "кино", "kino club", "a" * 41]
)
def test_bad_addresses_are_refused(slug: str) -> None:
    with pytest.raises(ValidationError):
        CommunityCreate(slug=slug, name="Киноклуб")


@pytest.mark.asyncio
async def test_ordinary_people_may_not_create() -> None:
    user = person()
    service, communities = service_for(user, None)

    with pytest.raises(CommunityCreateForbiddenError):
        await service.create(user.id, NEW)
    communities.create.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(("is_test", "is_admin"), [(True, False), (False, True)])
async def test_test_accounts_and_admins_create_and_own_it(
    *, is_test: bool, is_admin: bool
) -> None:
    user = person(is_test=is_test, is_admin=is_admin)
    service, communities = service_for(user, public(user))

    profile = await service.create(user.id, NEW)

    communities.create.assert_awaited_once_with(
        user.id, "kino-club", "Киноклуб", "О фильмах", None
    )
    assert profile.slug == "kino-club"
    assert profile.can_publish is True


@pytest.mark.asyncio
async def test_taken_address_is_a_conflict() -> None:
    user = person(is_test=True)
    service, _ = service_for(user, None)

    with pytest.raises(CommunitySlugTakenError):
        await service.create(user.id, NEW)


@pytest.mark.asyncio
async def test_only_the_owner_edits() -> None:
    owner, other = person(is_test=True), person(is_test=True)
    service, communities = service_for(other, None)
    communities.public_by_slug.return_value = public(owner)

    with pytest.raises(CommunityPermissionError):
        await service.update("kino-club", other.id, CommunityUpdate(name="Чужое"))


@pytest.mark.asyncio
async def test_owner_edits_and_an_empty_value_clears() -> None:
    owner = person(is_test=True)
    community = public(owner)
    community.description, community.category = "Старое", "Кино"
    service, communities = service_for(owner, None)
    communities.public_by_slug.return_value = community

    await service.update(
        "kino-club", owner.id, CommunityUpdate(name="Киноклуб 2", category="")
    )

    assert community.name == "Киноклуб 2"
    assert community.category is None
    assert community.description == "Старое"


@pytest.mark.asyncio
async def test_only_the_owner_changes_the_picture() -> None:
    owner, other = person(is_test=True), person(is_test=True)
    service, communities = service_for(other, None)
    communities.public_by_slug.return_value = public(owner)

    with pytest.raises(CommunityPermissionError):
        await service.change_avatar("kino-club", other.id, "image/png", b"png")
    communities.set_avatar.assert_not_awaited()


@pytest.mark.asyncio
async def test_picture_link_carries_a_version_of_its_bytes() -> None:
    owner = person(is_test=True)
    community = public(owner)
    service, communities = service_for(owner, None)
    communities.public_by_slug.return_value = community

    await service.change_avatar("kino-club", owner.id, "image/png", b"one")
    first = communities.set_avatar.await_args.args[3]
    await service.change_avatar("kino-club", owner.id, "image/png", b"two")
    second = communities.set_avatar.await_args.args[3]

    assert first.startswith("/feed/communities/kino-club/avatar?v=")
    assert first != second


@pytest.mark.asyncio
async def test_a_community_without_a_picture_has_none_to_show() -> None:
    owner = person(is_test=True)
    service, communities = service_for(owner, None)
    communities.public_by_slug.return_value = public(owner)
    communities.get_avatar.return_value = None

    with pytest.raises(CommunityNotFoundError):
        await service.avatar("kino-club")
