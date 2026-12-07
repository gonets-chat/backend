# ruff: noqa: S101, PLR2004
"""Act-as: the switch, the key, the limit and the address list guard the path; only test
accounts get a token; act-as sessions stop when the switch goes off."""

from collections.abc import Iterator
from datetime import UTC, datetime
from hashlib import sha256
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from api.dependencies import _request_token, get_rate_limiter
from api.v1.act_as import act_as_router, get_act_as_service
from config import settings
from dto.act_as import ActAsUser
from exc import ActAsNotTestAccountError
from infrastructure.models import ActAsGrant, User, UserSession
from logic.services.act_as import ActAsService
from make_test_users import EMAIL_DOMAIN, PEOPLE, plan
from tokens import verify_access_token

KEY = "a-long-random-act-as-key"


class AllowAll:
    async def consume(self, *_args: object, **_kwargs: object) -> int:
        return 0


class BlockAll:
    async def consume(self, *_args: object, **_kwargs: object) -> int:
        return 42


class FakeService:
    async def test_users(self) -> list[ActAsUser]:
        return [
            ActAsUser(id=uuid4(), username="bot", first_name="Бот", second_name="Тест")
        ]


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ACT_AS_ENABLED", True)
    monkeypatch.setattr(settings, "ACT_AS_KEY_SHA256", sha256(KEY.encode()).hexdigest())
    monkeypatch.setattr(settings, "ACT_AS_ALLOWED_IPS", frozenset())


def make_client(limiter: type = AllowAll) -> TestClient:
    app = FastAPI()
    app.include_router(act_as_router)
    app.dependency_overrides[get_rate_limiter] = limiter
    app.dependency_overrides[get_act_as_service] = FakeService
    return TestClient(app)


@pytest.fixture
def client(enabled: None) -> Iterator[TestClient]:  # noqa: ARG001 - switches act-as on
    with make_client() as test_client:
        yield test_client


def test_switched_off_looks_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ACT_AS_ENABLED", False)
    with make_client() as client:
        assert (
            client.get("/admin/act-as/users", headers={"X-Act-As-Key": KEY}).status_code
            == 404
        )


def test_without_a_key_hash_it_stays_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ACT_AS_ENABLED", True)
    monkeypatch.setattr(settings, "ACT_AS_KEY_SHA256", "")
    with make_client() as client:
        assert (
            client.get("/admin/act-as/users", headers={"X-Act-As-Key": ""}).status_code
            == 404
        )


@pytest.mark.parametrize("headers", [{}, {"X-Act-As-Key": "wrong"}])
def test_wrong_or_missing_key_is_refused(
    client: TestClient, headers: dict[str, str]
) -> None:
    assert client.get("/admin/act-as/users", headers=headers).status_code == 401


def test_right_key_lists_test_accounts(client: TestClient) -> None:
    response = client.get("/admin/act-as/users", headers={"X-Act-As-Key": KEY})

    assert response.status_code == 200
    assert response.json()[0]["username"] == "bot"


@pytest.mark.usefixtures("enabled")
def test_limit_comes_before_the_key() -> None:
    with make_client(BlockAll) as client:
        response = client.get("/admin/act-as/users", headers={"X-Act-As-Key": KEY})

    assert response.status_code == 429
    assert response.headers["retry-after"] == "42"


def test_address_list_is_enforced(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ACT_AS_ALLOWED_IPS", frozenset({"203.0.113.7"}))

    assert (
        client.get("/admin/act-as/users", headers={"X-Act-As-Key": KEY}).status_code
        == 403
    )


def user(*, is_test: bool, banned: bool = False) -> User:
    return User(
        id=uuid4(),
        username="bot_anna",
        first_name="Анна",
        second_name="Тест",
        email="bot@example.com",
        is_test=is_test,
        banned_at=datetime.now(UTC) if banned else None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("is_test", "banned"), [(False, False), (True, True)])
async def test_only_live_test_accounts_get_a_token(
    *, is_test: bool, banned: bool
) -> None:
    session = MagicMock()
    session.get = AsyncMock(return_value=user(is_test=is_test, banned=banned))
    session.flush = AsyncMock()

    with pytest.raises(ActAsNotTestAccountError):
        await ActAsService(session).issue(uuid4(), "198.51.100.2")
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_token_belongs_to_an_act_as_session_and_is_logged() -> None:
    target = user(is_test=True)
    session = MagicMock()
    session.get = AsyncMock(return_value=target)
    session.flush = AsyncMock()

    token = await ActAsService(session).issue(target.id, "198.51.100.2")

    added = [call.args[0] for call in session.add.call_args_list]
    started = next(item for item in added if isinstance(item, UserSession))
    grant = next(item for item in added if isinstance(item, ActAsGrant))
    payload = verify_access_token(token.access_token).payload
    assert started.act_as is True
    assert started.user_id == target.id
    assert grant.session_id == started.id
    assert grant.ip_address == "198.51.100.2"
    assert payload.sub == str(target.id)
    assert payload.sid == started.id
    assert token.user.username == "bot_anna"


def request_with(headers: dict[str, str]) -> Request:
    raw = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
    return Request({"type": "http", "headers": raw})


def test_bearer_header_is_read_when_there_is_no_cookie() -> None:
    assert (
        _request_token(request_with({"Authorization": "Bearer abc.def"})) == "abc.def"
    )


def test_cookie_comes_first() -> None:
    request = request_with(
        {"Cookie": "access_token=from-cookie", "Authorization": "Bearer x"}
    )
    assert _request_token(request) == "from-cookie"


@pytest.mark.parametrize("value", ["", "Basic abc", "Bearer", "Bearer   "])
def test_other_headers_give_no_token(value: str) -> None:
    assert _request_token(request_with({"Authorization": value})) is None


def test_test_users_are_numbered_and_named_from_the_list() -> None:
    planned = plan(22, "bot")

    assert [item.username for item in planned[:2]] == ["bot_01", "bot_02"]
    assert planned[0].email == f"bot_01@{EMAIL_DOMAIN}"
    assert (planned[0].first_name, planned[0].second_name) == PEOPLE[0][:2]
    # Past the list the names come round again; logins stay unique.
    assert planned[len(PEOPLE)].first_name == PEOPLE[0][0]
    assert len({item.username for item in planned}) == 22
