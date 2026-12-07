"""Действовать от имени тестовых аккаунтов: сайт наполняет программа или нейросеть.

Вход только по ключу `X-Act-As-Key`, без входа администратора: ключ не даёт прав
админки, а лишь выдаёт короткие токены аккаунтов, отмеченных тестовыми. Пока
ACT_AS_ENABLED выключен, ручек как будто нет (404), а выданные токены не работают.
"""

import hmac
from hashlib import sha256
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from api.dependencies import RateLimiterDep, SessionDep
from config import settings
from dto.act_as import ActAsToken, ActAsUser
from logic.services.act_as import ActAsService

act_as_router = APIRouter(prefix="/admin/act-as", tags=["Act as"])


def get_act_as_service(session: SessionDep) -> ActAsService:
    return ActAsService(session)


ActAsServiceDep = Annotated[ActAsService, Depends(get_act_as_service)]


async def require_act_as_key(request: Request, limiter: RateLimiterDep) -> str | None:
    """The caller's address, once the switch, the limit, the list and the key pass."""
    if not settings.ACT_AS_ENABLED or not settings.ACT_AS_KEY_SHA256:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    ip = request.client.host if request.client else None
    # Counted before the key is looked at, so the key can't be guessed by many tries.
    wait = await limiter.consume(
        "act-as", ip or "unknown", limit=settings.ACT_AS_REQUESTS_PER_MINUTE, window=60
    )
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, headers={"Retry-After": str(wait)}
        )
    if settings.ACT_AS_ALLOWED_IPS and ip not in settings.ACT_AS_ALLOWED_IPS:
        raise HTTPException(status.HTTP_403_FORBIDDEN)
    key = request.headers.get("x-act-as-key", "")
    digest = sha256(key.encode()).hexdigest()
    if not key or not hmac.compare_digest(digest, settings.ACT_AS_KEY_SHA256.lower()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED)
    return ip


CallerIpDep = Annotated[str | None, Depends(require_act_as_key)]


@act_as_router.get(
    "/users",
    summary="Тестовые аккаунты, от имени которых можно действовать",
    dependencies=[Depends(require_act_as_key)],
)
async def test_users(service: ActAsServiceDep) -> list[ActAsUser]:
    return await service.test_users()


@act_as_router.post(
    "/{user_id}",
    status_code=status.HTTP_201_CREATED,
    summary="Токен тестового аккаунта: дальше `Authorization: Bearer <token>`",
)
async def act_as(
    user_id: UUID, ip: CallerIpDep, service: ActAsServiceDep
) -> ActAsToken:
    return await service.issue(user_id, ip)
