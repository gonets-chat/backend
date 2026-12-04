"""Ограничивает частоту операций атомарными счётчиками Redis."""

from hashlib import sha256
from typing import Protocol

from redis.asyncio import Redis

from config import settings

_INCREMENT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {count, redis.call('TTL', KEYS[1])}
"""


class RateLimiter(Protocol):
    async def consume(
        self, bucket: str, identity: str, *, limit: int, window: int
    ) -> int:
        """Возвращает секунды до следующей попытки или 0 для разрешённого запроса."""
        ...


class RedisRateLimiter:
    def __init__(self) -> None:
        self.redis = Redis.from_url(settings.redis_url, socket_timeout=2)

    async def consume(
        self, bucket: str, identity: str, *, limit: int, window: int
    ) -> int:
        digest = sha256(identity.encode()).hexdigest()
        count, ttl = await self.redis.eval(
            _INCREMENT, 1, f"gonets:rate:{bucket}:{digest}", window
        )
        return max(1, ttl) if count > limit else 0

    async def close(self) -> None:
        await self.redis.aclose()


rate_limiter = RedisRateLimiter()
