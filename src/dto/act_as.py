"""Тестовые аккаунты, токены act-as и журнал их выдачи."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ActAsUser(BaseModel):
    id: UUID
    username: str
    first_name: str
    second_name: str

    model_config = ConfigDict(from_attributes=True)


class ActAsToken(BaseModel):
    """Send it as `Authorization: Bearer <access_token>` with any API request."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105 - the OAuth word, not a secret
    expires_at: datetime
    user: ActAsUser


class ActAsGrantItem(BaseModel):
    id: UUID
    user_id: UUID
    username: str
    ip_address: str | None
    created_at: datetime
    expires_at: datetime
