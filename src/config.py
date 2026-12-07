"""Loads and validates application settings from environment variables."""

import re
from email.utils import parseaddr
from pathlib import Path
from typing import Literal, Self
from urllib.parse import quote, urlsplit

from pydantic import (
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from exc import SettingsValidationError

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE_PATH = BASE_DIR / ".env"


class Settings(BaseSettings):
    APP_NAME: str = "OpenVerse Messanger"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False

    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str

    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    DEFAULT_CACHE_LIFETIME: int = 300

    WS_ALLOWED_ORIGINS: frozenset[str] = Field(min_length=1)
    MAX_WS_PAYLOAD_BYTES: int = Field(default=65_536, ge=1_024)
    MAX_CONNECTIONS_PER_USER: int = Field(default=5, ge=1)
    LOGIN_ATTEMPTS_PER_IP: int = Field(default=40, ge=1)
    LOGIN_ATTEMPTS_PER_IDENTITY: int = Field(default=8, ge=1)
    WS_COMMANDS_PER_WINDOW: int = Field(default=60, ge=1)
    WS_IDLE_TIMEOUT_SECONDS: int = Field(default=60, ge=10)

    # Почта: в разработке код пишется в лог, на сервере письмо уходит по SMTP.
    EMAIL_BACKEND: Literal["console", "smtp"] = "console"
    EMAIL_CODE_TTL_SECONDS: int = Field(default=600, ge=60)
    EMAIL_CODE_MAX_ATTEMPTS: int = Field(default=5, ge=1)
    EMAIL_RESEND_COOLDOWN_SECONDS: int = Field(default=60, ge=1)
    EMAIL_SENDS_PER_HOUR: int = Field(default=5, ge=1)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_STARTTLS: bool = True
    SMTP_SSL: bool = False

    # Документация API (/docs, /redoc, /openapi.json) открыта только одному админу.
    # Пока имя или хеш пароля не заданы, она закрыта для всех.
    DOCS_ADMIN_USERNAME: str = ""
    DOCS_ADMIN_PASSWORD_HASH: str = ""
    DOCS_SESSION_HOURS: int = Field(default=8, ge=1)

    # Действовать от имени тестовых аккаунтов (POST /admin/act-as/{user_id}),
    # чтобы наполнить сайт. Выключено по умолчанию; ключ хранится хешем SHA-256
    # (скрипт make_act_as_key). Выключение сразу закрывает все такие сессии.
    ACT_AS_ENABLED: bool = False
    ACT_AS_KEY_SHA256: str = ""
    ACT_AS_TOKEN_MINUTES: int = Field(default=30, ge=1, le=120)
    ACT_AS_ALLOWED_IPS: frozenset[str] = frozenset()
    ACT_AS_REQUESTS_PER_MINUTE: int = Field(default=30, ge=1)

    SECRET_KEY: str = Field(min_length=32)
    ALGORITHM: str = "HS256"

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("WS_ALLOWED_ORIGINS")
    @classmethod
    def validate_ws_allowed_origins(
        cls,
        origins: frozenset[str],
    ) -> frozenset[str]:
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username is not None
                or parsed.password is not None
            ):
                msg = f"Invalid WebSocket origin: {origin!r}"
                raise ValueError(msg)

        return origins

    @field_validator("SMTP_SSL")
    @classmethod
    def validate_smtp_security(cls, use_ssl: bool, info: ValidationInfo) -> bool:  # noqa: FBT001
        if use_ssl and info.data.get("SMTP_STARTTLS"):
            msg = "SMTP_SSL and SMTP_STARTTLS cannot both be enabled"
            raise ValueError(msg)
        return use_ssl

    @model_validator(mode="after")
    def validate_smtp_settings(self) -> Self:
        if self.EMAIL_BACKEND == "smtp" and not (self.SMTP_HOST and self.SMTP_FROM):
            msg = "SMTP_HOST and SMTP_FROM are required when EMAIL_BACKEND=smtp"
            raise ValueError(msg)
        if self.SMTP_FROM and not re.fullmatch(
            r"[^\s@<>]+@[^\s@<>]+", parseaddr(self.SMTP_FROM)[1]
        ):
            msg = "SMTP_FROM must look like 'Name <user@example.com>' or an address"
            raise ValueError(msg)
        return self

    @property
    def redis_url(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    @property
    def database_url(self) -> str:
        user = quote(self.POSTGRES_USER, safe="")
        password = quote(self.POSTGRES_PASSWORD, safe="")
        database = quote(self.POSTGRES_DB, safe="")
        return (
            f"postgresql+asyncpg://{user}:{password}@{self.POSTGRES_HOST}:"
            f"{self.POSTGRES_PORT}/{database}"
        )


def load_settings() -> Settings:
    try:
        return Settings()  # type: ignore[reportCallIssue]
    except ValidationError as exc:
        raise SettingsValidationError from exc


settings = load_settings()
