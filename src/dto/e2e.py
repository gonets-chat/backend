"""Данные сквозного шифрования: ключи людей и шифр сообщений.

Браузер шифрует всё сам; сервер хранит строки base64url и проверяет только их форму.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from dto.base import DTOBase

B64 = r"^[A-Za-z0-9_-]+$"
type Base64 = Annotated[str, Field(pattern=B64, max_length=120)]


class E2EPayload(DTOBase):
    """Шифр одного сообщения.

    Текст (и ключ файла, и цитата ответа) зашифрованы случайным ключом сообщения;
    этот ключ лежит в keys отдельно для каждого участника, зашифрованный через
    ECDH одноразового ключа epk и открытого ключа участника.
    """

    v: Literal[1] = 1
    epk: Base64
    iv: Annotated[str, Field(pattern=B64, max_length=24)]
    data: Annotated[str, Field(pattern=B64, max_length=16_000)]
    keys: Annotated[dict[UUID, Base64], Field(min_length=1, max_length=1_000)]


class E2EBackup(DTOBase):
    """Закрытый ключ, зашифрованный ключом из пароля (PBKDF2-SHA256)."""

    salt: Annotated[str, Field(pattern=B64, max_length=44)]
    iv: Annotated[str, Field(pattern=B64, max_length=24)]
    data: Annotated[str, Field(pattern=B64, max_length=400)]
    iterations: Annotated[int, Field(ge=100_000, le=10_000_000)]


class E2EKey(DTOBase):
    public_key: Base64
    backup: E2EBackup


class MemberKey(DTOBase):
    user_id: UUID
    # Нет ключа — человек ещё не включил шифрование; писать ему можно только открыто.
    public_key: str | None = None
