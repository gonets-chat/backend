"""Выдаёт и проверяет коды подтверждения почты; в Redis лежит только их HMAC."""

import hmac
import secrets
from hashlib import sha256
from uuid import UUID

from redis.asyncio import Redis

from config import settings
from exc import InvalidVerificationCodeError, VerificationCodeExpiredError


def _digest(user_id: UUID, code: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(), f"{user_id}:{code}".encode(), sha256
    ).hexdigest()


def email_hint(email: str) -> str:
    """Прячет адрес, чтобы на экране было видно только, куда ушло письмо."""
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}" if domain else "***"


class EmailVerificationService:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    @staticmethod
    def _key(user_id: UUID) -> str:
        return f"gonets:emailcode:{user_id}"

    async def issue(self, user_id: UUID) -> str:
        """Создаёт новый код; прежний перестаёт действовать."""
        code = f"{secrets.randbelow(10**6):06d}"
        key = self._key(user_id)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.delete(key)
            pipe.hset(key, mapping={"digest": _digest(user_id, code), "attempts": 0})
            pipe.expire(key, settings.EMAIL_CODE_TTL_SECONDS)
            await pipe.execute()
        return code

    async def verify(self, user_id: UUID, code: str) -> None:
        key = self._key(user_id)
        stored = await self.redis.hget(key, "digest")
        if stored is None:
            raise VerificationCodeExpiredError
        attempts = await self.redis.hincrby(key, "attempts", 1)
        if attempts > settings.EMAIL_CODE_MAX_ATTEMPTS:
            await self.redis.delete(key)
            raise VerificationCodeExpiredError
        expected = stored.decode() if isinstance(stored, bytes) else stored
        if not hmac.compare_digest(expected, _digest(user_id, code.strip())):
            raise InvalidVerificationCodeError
        await self.redis.delete(key)

    async def close(self) -> None:
        await self.redis.aclose()


email_verification = EmailVerificationService(
    Redis.from_url(settings.redis_url, socket_timeout=2)
)
