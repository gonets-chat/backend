"""Доставляет письма в лог или через SMTP-сервер."""

# ruff: noqa: RUF001

from email.message import EmailMessage as MimeMessage
from email.utils import parseaddr

import aiosmtplib

from config import Settings
from infrastructure.email.message import EmailMessage, EmailTransport
from logger import get_configured_logger

logger = get_configured_logger(__name__)


class ConsoleTransport:
    """Пишет письмо в лог: так код видно при разработке без почтового сервера."""

    async def send(self, message: EmailMessage) -> None:
        logger.warning(
            "Письмо (EMAIL_BACKEND=console) для %s\nТема: %s\n%s",
            message.to,
            message.subject,
            message.text,
        )


class SmtpTransport:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def send(self, message: EmailMessage) -> None:
        mime = MimeMessage()
        mime["From"] = self.settings.SMTP_FROM
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.text)
        if message.html:
            mime.add_alternative(message.html, subtype="html")
        await aiosmtplib.send(
            mime,
            sender=parseaddr(self.settings.SMTP_FROM)[1],
            hostname=self.settings.SMTP_HOST,
            port=self.settings.SMTP_PORT,
            username=self.settings.SMTP_USER or None,
            password=self.settings.SMTP_PASSWORD or None,
            start_tls=self.settings.SMTP_STARTTLS,
            use_tls=self.settings.SMTP_SSL,
            timeout=15,
        )


def build_transport(settings: Settings) -> EmailTransport:
    if settings.EMAIL_BACKEND == "smtp":
        return SmtpTransport(settings)
    return ConsoleTransport()
