"""Ключи сквозного шифрования: свой ключ с резервной копией и ключи участников чата."""

from uuid import UUID

from fastapi import APIRouter

from api.dependencies import MessageServiceDep, SessionDep, VerifyAccessTokenDep
from dto.e2e import E2EKey, MemberKey
from exc import E2EKeyNotFoundError
from infrastructure.repositories.user_key import UserKeyRepository

e2e_router = APIRouter(tags=["E2E"])


@e2e_router.get("/users/me/e2e-key", summary="Свой ключ и резервная копия ключа")
async def get_my_key(token: VerifyAccessTokenDep, session: SessionDep) -> E2EKey:
    key = await UserKeyRepository(session).get(UUID(token.payload.sub))
    if key is None:
        raise E2EKeyNotFoundError
    return E2EKey(public_key=key.public_key, backup=key.backup)


@e2e_router.put(
    "/users/me/e2e-key",
    summary="Включить шифрование или заменить ключ",
    description=(
        "Новый ключ заменяет старый: сообщения, зашифрованные старым ключом, "
        "больше не прочитать."
    ),
)
async def save_my_key(
    obj: E2EKey, token: VerifyAccessTokenDep, session: SessionDep
) -> E2EKey:
    key = await UserKeyRepository(session).save(
        UUID(token.payload.sub), obj.public_key, obj.backup.model_dump()
    )
    return E2EKey(public_key=key.public_key, backup=key.backup)


@e2e_router.get("/chat/{chat_id}/keys", summary="Открытые ключи участников чата")
async def get_chat_keys(
    chat_id: UUID,
    token: VerifyAccessTokenDep,
    service: MessageServiceDep,
    session: SessionDep,
) -> list[MemberKey]:
    await service.access_service.require_chat_member(chat_id, UUID(token.payload.sub))
    rows = await UserKeyRepository(session).chat_keys(chat_id)
    return [MemberKey(user_id=user_id, public_key=key) for user_id, key in rows]
