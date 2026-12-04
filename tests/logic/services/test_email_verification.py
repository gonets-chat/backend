from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from config import settings
from dto.user import UserCreate
from exc import (
    EmailAlreadyExistsError,
    InvalidVerificationCodeError,
    VerificationCodeExpiredError,
)
from infrastructure.email.message import EmailMessage
from infrastructure.email.service import EmailService, verification_message
from infrastructure.repositories.user import UserRepository
from logic.services.email_verification import EmailVerificationService, email_hint
from logic.services.user import UserService


class FakePipeline:
    def __init__(self, redis: FakeRedis) -> None:
        self.redis = redis
        self.calls: list[tuple] = []

    async def __aenter__(self) -> FakePipeline:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    def delete(self, key: str) -> None:
        self.calls.append(("delete", key))

    def hset(self, key: str, mapping: dict) -> None:
        self.calls.append(("hset", key, mapping))

    def expire(self, key: str, seconds: int) -> None:
        self.calls.append(("expire", key, seconds))

    async def execute(self) -> None:
        for name, key, *rest in self.calls:
            if name == "delete":
                self.redis.data.pop(key, None)
            elif name == "hset":
                self.redis.data[key] = dict(rest[0])
            else:
                self.redis.ttl[key] = rest[0]


class FakeRedis:
    """The few Redis commands the verification code store uses."""

    def __init__(self) -> None:
        self.data: dict[str, dict] = {}
        self.ttl: dict[str, int] = {}

    def pipeline(self, *, transaction: bool = True) -> FakePipeline:  # noqa: ARG002
        return FakePipeline(self)

    async def hget(self, key: str, field: str) -> str | None:
        return self.data.get(key, {}).get(field)

    async def hincrby(self, key: str, field: str, amount: int) -> int:
        self.data[key][field] += amount
        return self.data[key][field]

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)


@pytest.fixture
def redis() -> FakeRedis:
    return FakeRedis()


@pytest.fixture
def codes(redis: FakeRedis) -> EmailVerificationService:
    return EmailVerificationService(redis)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_code_is_six_digits_and_stored_only_as_hmac(
    codes: EmailVerificationService, redis: FakeRedis
) -> None:
    user_id = uuid4()
    code = await codes.issue(user_id)

    stored = redis.data[f"gonets:emailcode:{user_id}"]
    assert len(code) == 6
    assert code.isdigit()
    assert code not in stored["digest"]
    assert redis.ttl[f"gonets:emailcode:{user_id}"] == settings.EMAIL_CODE_TTL_SECONDS


@pytest.mark.asyncio
async def test_correct_code_works_once(codes: EmailVerificationService) -> None:
    user_id = uuid4()
    code = await codes.issue(user_id)

    await codes.verify(user_id, code)
    with pytest.raises(VerificationCodeExpiredError):
        await codes.verify(user_id, code)


@pytest.mark.asyncio
async def test_wrong_code_is_rejected_and_other_users_code_does_not_fit(
    codes: EmailVerificationService,
) -> None:
    first, second = uuid4(), uuid4()
    first_code = await codes.issue(first)
    await codes.issue(second)

    with pytest.raises(InvalidVerificationCodeError):
        await codes.verify(second, first_code)


@pytest.mark.asyncio
async def test_code_burns_after_too_many_attempts(
    codes: EmailVerificationService,
) -> None:
    user_id = uuid4()
    code = await codes.issue(user_id)

    for _ in range(settings.EMAIL_CODE_MAX_ATTEMPTS):
        with pytest.raises(InvalidVerificationCodeError):
            await codes.verify(user_id, "000000" if code != "000000" else "111111")
    with pytest.raises(VerificationCodeExpiredError):
        await codes.verify(user_id, code)


@pytest.mark.asyncio
async def test_new_code_replaces_the_old_one(codes: EmailVerificationService) -> None:
    user_id = uuid4()
    old = await codes.issue(user_id)
    new = await codes.issue(user_id)

    if old != new:
        with pytest.raises(InvalidVerificationCodeError):
            await codes.verify(user_id, old)
    await codes.verify(user_id, new)


@pytest.mark.asyncio
async def test_missing_code_means_expired(codes: EmailVerificationService) -> None:
    with pytest.raises(VerificationCodeExpiredError):
        await codes.verify(uuid4(), "123456")


def test_email_hint_hides_the_address() -> None:
    assert email_hint("anna@mail.ru") == "a***@mail.ru"
    assert email_hint("broken") == "***"


def test_verification_message_contains_code_and_lifetime() -> None:
    message = verification_message("a@example.com", "123456", 10)

    assert "123456" in message.text
    assert "123456" in (message.html or "")
    assert "10 мин" in message.text
    assert message.to == "a@example.com"


@pytest.mark.asyncio
async def test_failed_delivery_does_not_raise() -> None:
    transport = AsyncMock()
    transport.send.side_effect = ConnectionError("smtp is down")

    await EmailService(transport).send_verification_code("a@example.com", "123456")

    transport.send.assert_awaited_once()
    assert isinstance(transport.send.await_args.args[0], EmailMessage)


def _registration() -> UserCreate:
    return UserCreate(
        username="newname",
        email="owner@example.com",
        password="password-123",
        first_name="Новое",
        second_name="Имя",
    )


@pytest.mark.asyncio
async def test_verified_address_cannot_be_registered_again() -> None:
    repository = AsyncMock(spec=UserRepository)
    repository.get_by_email.return_value = SimpleNamespace(
        email_verified_at=datetime.now(UTC)
    )

    with pytest.raises(EmailAlreadyExistsError):
        await UserService(repository).register_user(_registration())
    repository.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_unverified_address_restarts_registration_instead_of_failing() -> None:
    existing = SimpleNamespace(email_verified_at=None)
    repository = AsyncMock(spec=UserRepository)
    repository.get_by_email.return_value = existing
    repository.restart_registration.return_value = SimpleNamespace(
        id=uuid4(),
        username="newname",
        email="owner@example.com",
        first_name="Новое",
        second_name="Имя",
        avatar_url=None,
        email_verified_at=None,
    )

    result = await UserService(repository).register_user(_registration())

    repository.restart_registration.assert_awaited_once()
    repository.create.assert_not_awaited()
    assert result.username == "newname"
