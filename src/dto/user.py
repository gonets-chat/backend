from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from exc import LoginMethodAmbiguousError, LoginMethodRequiredError


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=8)
    first_name: str = Field(..., min_length=1, max_length=50)
    second_name: str = Field(..., min_length=1, max_length=50)
    avatar_url: str | None = None


class UserLogin(BaseModel):
    username: str | None = None
    email: EmailStr | None = None
    password: str

    @model_validator(mode="after")
    def validate_login_method(self) -> Self:
        if not self.username and not self.email:
            raise LoginMethodRequiredError

        if self.username and self.email:
            raise LoginMethodAmbiguousError

        return self


class VerificationCode(BaseModel):
    """Кто подтверждает почту (логин или адрес) и какой код он получил."""

    username: str | None = None
    email: EmailStr | None = None
    code: str = Field(pattern=r"^\d{6}$")

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if bool(self.username) == bool(self.email):
            raise LoginMethodRequiredError
        return self


class CodeResend(BaseModel):
    username: str | None = None
    email: EmailStr | None = None

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if bool(self.username) == bool(self.email):
            raise LoginMethodRequiredError
        return self


class RegistrationResponse(BaseModel):
    """Аккаунт создан, но войти можно только после ввода кода из письма."""

    verification_required: bool = True
    email_hint: str


class UserResponse(BaseModel):
    id: UUID
    username: str
    email: EmailStr
    first_name: str
    second_name: str
    avatar_url: str | None = None
    email_verified_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class UserListItem(BaseModel):
    """Безопасные данные пользователя для списка поиска."""

    id: UUID
    username: str
    first_name: str
    second_name: str
    avatar_url: str | None = None
    bio: str | None = None
    last_seen_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]


class ProfileUpdate(BaseModel):
    """Что человек может поменять в профиле без пароля."""

    first_name: Name | None = None
    second_name: Name | None = None
    username: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=3, max_length=50),
        ]
        | None
    ) = None
    bio: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None
    ) = None


class AccountResponse(BaseModel):
    """Данные входа, которые видит только сам владелец."""

    email: EmailStr


class EmailChange(BaseModel):
    new_email: EmailStr
    current_password: str = Field(max_length=200)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=8, max_length=72)


class UserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=50)
    email: EmailStr | None = Field(default=None)
    password: str | None = Field(default=None)
    first_name: str | None = Field(default=None, min_length=1, max_length=50)
    second_name: str | None = Field(default=None, min_length=1, max_length=50)
    avatar_url: str | None = Field(default=None)
