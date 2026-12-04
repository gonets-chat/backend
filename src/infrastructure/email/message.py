"""Описывает письмо и способ его доставки."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str | None = None


class EmailTransport(Protocol):
    async def send(self, message: EmailMessage) -> None:
        """Доставляет письмо или поднимает исключение, если доставить не вышло."""
        ...
