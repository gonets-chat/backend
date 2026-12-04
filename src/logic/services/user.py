"""Управляет регистрацией и чтением данных пользователей."""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from asyncpg import NotNullViolationError, UniqueViolationError
from sqlalchemy.exc import IntegrityError

from dto.user import (
    AccountResponse,
    EmailChange,
    PasswordChange,
    ProfileUpdate,
    UserCreate,
    UserListItem,
    UserResponse,
)
from exc import (
    EmailAlreadyExistsError,
    RequiredUserFieldError,
    UsernameAlreadyExistsError,
    WrongPasswordError,
)
from infrastructure.exceptions import UserNotFoundError
from infrastructure.repositories.user import UserRepository

MAX_BCRYPT_PASSWORD_BYTES = 72


@dataclass(slots=True)
class UserService:
    repository: UserRepository

    async def get_user_by_id(self, user_id: UUID) -> UserResponse | None:
        user = await self.repository.get_by_id(user_id)
        if user is None:
            return None
        return UserResponse.model_validate(user)

    async def get_public_profile(self, user_id: UUID) -> UserListItem:
        user = await self.repository.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return UserListItem.model_validate(user)

    async def change_avatar(
        self, user_id: UUID, media_type: str, content: bytes
    ) -> UserListItem:
        """Сохранить картинку; метка версии в ссылке обновляет кэш браузера."""
        version = hashlib.sha256(content).hexdigest()[:10]
        await self.repository.set_avatar(
            user_id, media_type, content, f"/users/{user_id}/avatar?v={version}"
        )
        return await self.get_public_profile(user_id)

    async def touch_last_seen(self, user_id: UUID) -> datetime | None:
        return await self.repository.touch_last_seen(user_id)

    async def remove_avatar(self, user_id: UUID) -> UserListItem:
        await self.repository.remove_avatar(user_id)
        return await self.get_public_profile(user_id)

    async def get_avatar(self, user_id: UUID) -> tuple[str, bytes]:
        avatar = await self.repository.get_avatar(user_id)
        if avatar is None:
            raise UserNotFoundError(user_id)
        return avatar.media_type, avatar.content

    async def get_user_by_username(self, username: str) -> UserResponse | None:
        user = await self.repository.get_user_by_username(username)
        if user is None:
            return None
        return UserResponse.model_validate(user)

    async def register_user(self, user: UserCreate) -> UserResponse:
        existing = await self.repository.get_by_email(user.email)
        if existing is not None and existing.email_verified_at is not None:
            raise EmailAlreadyExistsError
        try:
            if existing is not None:
                # The address is unverified: restart the registration, and the
                # mailbox owner proves it with the emailed code.
                user_model = await self.repository.restart_registration(existing, user)
            else:
                user_model = await self.repository.create(user)
        except IntegrityError as exc:
            # SQLAlchemy оборачивает ошибку asyncpg: исходная лежит в __cause__.
            orig_error = exc.orig.__cause__ if exc.orig is not None else None

            if isinstance(orig_error, NotNullViolationError):
                raise RequiredUserFieldError from exc

            if isinstance(orig_error, UniqueViolationError):
                error_msg = str(orig_error)
                if "ix_users_email" in error_msg:
                    raise EmailAlreadyExistsError from exc
                if "ix_users_username" in error_msg:
                    raise UsernameAlreadyExistsError from exc

            raise
        return UserResponse.model_validate(user_model)

    async def find_for_verification(
        self, username: str | None, email: str | None
    ) -> UserResponse | None:
        user = await self.repository.get_user_by_username_or_email(
            username=username, email=email
        )
        return UserResponse.model_validate(user) if user is not None else None

    async def confirm_email(self, user_id: UUID) -> UserResponse:
        user = await self.repository.mark_email_verified(user_id)
        return UserResponse.model_validate(user)

    @staticmethod
    def _unique_violation(exc: IntegrityError) -> Exception | None:
        orig_error = exc.orig.__cause__ if exc.orig is not None else None
        if isinstance(orig_error, UniqueViolationError):
            message = str(orig_error)
            if "ix_users_email" in message:
                return EmailAlreadyExistsError()
            if "ix_users_username" in message:
                return UsernameAlreadyExistsError()
        return None

    async def update_profile(self, user_id: UUID, data: ProfileUpdate) -> UserListItem:
        changes: dict[str, str | None] = {}
        for field, value in data.model_dump(exclude_unset=True).items():
            if field == "bio":
                changes[field] = value or None
            elif value is not None:
                changes[field] = value
        try:
            user = await self.repository.update_profile(user_id, changes)
        except IntegrityError as exc:
            if (error := self._unique_violation(exc)) is not None:
                raise error from exc
            raise
        return UserListItem.model_validate(user)

    async def get_account(self, user_id: UUID) -> AccountResponse:
        user = await self.repository.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return AccountResponse(email=user.email)

    async def _require_password(self, user_id: UUID, password: str) -> None:
        user = await self.repository.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        if len(
            password.encode()
        ) > MAX_BCRYPT_PASSWORD_BYTES or not user.verify_password(password):
            raise WrongPasswordError

    async def change_email(self, user_id: UUID, data: EmailChange) -> AccountResponse:
        await self._require_password(user_id, data.current_password)
        try:
            await self.repository.set_email(user_id, data.new_email)
        except IntegrityError as exc:
            if (error := self._unique_violation(exc)) is not None:
                raise error from exc
            raise
        return AccountResponse(email=data.new_email)

    async def change_password(self, user_id: UUID, data: PasswordChange) -> None:
        await self._require_password(user_id, data.current_password)
        await self.repository.set_password(user_id, data.new_password)

    async def get_all_users(self, user_id: UUID) -> list[UserListItem]:
        users = await self.repository.get_all_users(user_id)
        return [UserListItem.model_validate(user) for user in users]
