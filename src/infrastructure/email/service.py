"""Собирает письма приложения и отправляет их выбранным способом."""

# ruff: noqa: RUF001, E501

from html import escape

from config import settings
from infrastructure.email.message import EmailMessage, EmailTransport
from infrastructure.email.transports import build_transport
from logger import get_configured_logger

logger = get_configured_logger(__name__)


def verification_message(to: str, code: str, ttl_minutes: int) -> EmailMessage:
    text = (
        f"Код подтверждения: {code}\n\n"
        f"Он действует {ttl_minutes} мин. "
        "Никому его не сообщайте. Если вы не регистрировались в OpenVerse, "
        "просто проигнорируйте это письмо."
    )
    html = (
        '<div style="font-family:system-ui,sans-serif;max-width:28rem">'
        "<p>Ваш код подтверждения:</p>"
        f'<p style="font-size:2rem;font-weight:700;letter-spacing:.35em">{escape(code)}</p>'
        f"<p>Он действует {ttl_minutes} мин. Никому его не сообщайте.</p>"
        "<p>Если вы не регистрировались в OpenVerse, просто проигнорируйте письмо.</p>"
        "</div>"
    )
    return EmailMessage(
        to=to, subject="Код подтверждения OpenVerse", text=text, html=html
    )


class EmailService:
    def __init__(self, transport: EmailTransport) -> None:
        self.transport = transport

    async def send_verification_code(self, to: str, code: str) -> None:
        """Отправляет код. Сбой не должен ломать запрос: человек нажмёт «ещё раз»."""
        message = verification_message(to, code, settings.EMAIL_CODE_TTL_SECONDS // 60)
        try:
            await self.transport.send(message)
        except Exception:
            logger.exception("Не удалось отправить код подтверждения")


email_service = EmailService(build_transport(settings))
