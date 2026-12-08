"""Defines application-specific exceptions."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID


@dataclass(eq=False)
class BaseError(Exception, ABC):
    @property
    @abstractmethod
    def message(self) -> str: ...

    def __str__(self) -> str:
        return self.message


class DatabaseError(Exception): ...


@dataclass(eq=False)
class DatabaseWriteError(BaseError):
    @property
    def message(self) -> str:
        return "Modifications are not allowed in read-only session"


class UsernameAlreadyExistsError(DatabaseError): ...


class EmailAlreadyExistsError(DatabaseError): ...


class RequiredUserFieldError(DatabaseError): ...


@dataclass(eq=False)
class TokenExpiredError(BaseError):
    @property
    def message(self) -> str:
        return "Access token has expired."


@dataclass(eq=False)
class InvalidTokenError(BaseError):
    @property
    def message(self) -> str:
        return "Invalid token."


@dataclass(eq=False)
class AccessTokenNotFoundError(BaseError):
    @property
    def message(self) -> str:
        return "Access token not found."


@dataclass(eq=False)
class InvalidCredentialsError(BaseError):
    @property
    def message(self) -> str:
        return "Invalid username or password"


@dataclass(eq=False)
class InvalidVerificationCodeError(BaseError):
    @property
    def message(self) -> str:
        return "Неверный код. Проверьте письмо и попробуйте ещё раз."


@dataclass(eq=False)
class VerificationCodeExpiredError(BaseError):
    @property
    def message(self) -> str:
        return "Код истёк или попыток не осталось. Запросите новый."


@dataclass(eq=False)
class ChatAlreadyExistsError(BaseError):
    user_id: str
    received_id: str

    @property
    def message(self) -> str:
        return (
            f"Direct chat between user '{self.user_id}' and "
            f"'{self.received_id}' already exists."
        )


@dataclass(eq=False)
class DirectChatSelfError(BaseError):
    user_id: UUID

    @property
    def message(self) -> str:
        return "Нельзя создать личный чат \u0441 самим собой."


@dataclass(eq=False)
class ChatNotFoundError(BaseError):
    chat_id: UUID

    @property
    def message(self) -> str:
        return f"Chat with id '{self.chat_id}' not found."


@dataclass(eq=False)
class MessageNotFoundError(BaseError):
    message_id: UUID

    @property
    def message(self) -> str:
        return f"Message with id '{self.message_id}' not found."


@dataclass(eq=False)
class PostNotFoundError(BaseError):
    @property
    def message(self) -> str:
        return "Пост не найден."


@dataclass(eq=False)
class PermissionDeniedError(BaseError):
    # Identifier reserved for future access-violation statistics.
    user_id: UUID

    @property
    def message(self) -> str:
        return "Вы не можете это сделать \u0441 чужим сообщением!"


@dataclass(eq=False)
class PostPermissionError(PermissionDeniedError):
    @property
    def message(self) -> str:
        return "Удалить запись может только её автор или владелец сообщества."


@dataclass(eq=False)
class PostCommentPermissionError(PermissionDeniedError):
    @property
    def message(self) -> str:
        return "Только автор может удалить комментарий."


@dataclass(eq=False)
class PostCommentNotFoundError(BaseError):
    @property
    def message(self) -> str:
        return "Комментарий не найден."


@dataclass(eq=False)
class ChatAccessDeniedError(PermissionDeniedError):
    chat_id: UUID

    @property
    def message(self) -> str:
        return "\u0423 вас нет доступа к этому чату."


@dataclass(eq=False)
class ReadReceiptPermissionError(PermissionDeniedError):
    @property
    def message(self) -> str:
        return "Прочтение подтверждает только получатель сообщения."


@dataclass(eq=False)
class LoginMethodRequiredError(BaseError, ValueError):
    @property
    def message(self) -> str:
        return "Необходимо указать либо имя пользователя, либо электронную почту"


@dataclass(eq=False)
class LoginMethodAmbiguousError(BaseError, ValueError):
    @property
    def message(self) -> str:
        return "Нельзя указывать одновременно имя пользователя и электронную почту"


@dataclass(eq=False)
class SettingsValidationError(BaseError):
    @property
    def message(self) -> str:
        return "Application settings are invalid."


@dataclass(eq=False)
class FriendshipConflictError(BaseError):
    @property
    def message(self) -> str:
        return "Состояние заявки изменилось."


@dataclass(eq=False)
class CommunityNotFoundError(BaseError):
    @property
    def message(self) -> str:
        return "Сообщество не найдено."


@dataclass(eq=False)
class CommunityPermissionError(PermissionDeniedError):
    @property
    def message(self) -> str:
        return "Действие доступно владельцу сообщества."


@dataclass(eq=False)
class CommunityCreateForbiddenError(PermissionDeniedError):
    @property
    def message(self) -> str:
        return "Создавать сообщества могут тестовые аккаунты и администраторы."


@dataclass(eq=False)
class CommunitySlugTakenError(BaseError):
    @property
    def message(self) -> str:
        return "Такой адрес сообщества уже занят."


@dataclass(eq=False)
class RefreshConflictError(BaseError):
    @property
    def message(self) -> str:
        return "Сессия уже обновлена в другой вкладке."


@dataclass(eq=False)
class AttachmentTooLargeError(BaseError):
    @property
    def message(self) -> str:
        return "Размер вложения превышает 10 МБ."


@dataclass(eq=False)
class InvalidAttachmentError(BaseError):
    @property
    def message(self) -> str:
        return "Выберите файл JPEG, PNG, WebP или PDF."


@dataclass(eq=False)
class WrongPasswordError(BaseError):
    @property
    def message(self) -> str:
        return "Неверный текущий пароль."


@dataclass(eq=False)
class GroupTooLargeError(BaseError):
    @property
    def message(self) -> str:
        return "Группа вмещает не больше 200 участников."


@dataclass(eq=False)
class AttachmentChatTypeError(BaseError):
    @property
    def message(self) -> str:
        return "Вложения доступны в личных чатах."


@dataclass(eq=False)
class AdminRequiredError(PermissionDeniedError):
    @property
    def message(self) -> str:
        return "Раздел доступен только администраторам."


@dataclass(eq=False)
class AdminSelfActionError(BaseError):
    @property
    def message(self) -> str:
        return "Нельзя заблокировать себя или лишить себя прав администратора."


@dataclass(eq=False)
class UserBannedError(BaseError):
    @property
    def message(self) -> str:
        return "Аккаунт заблокирован администратором."


@dataclass(eq=False)
class ActAsNotTestAccountError(BaseError):
    user_id: UUID

    @property
    def message(self) -> str:
        return "Действовать можно только от имени тестового аккаунта."


@dataclass(eq=False)
class EmptyPostError(BaseError):
    @property
    def message(self) -> str:
        return "Добавьте текст или хотя бы одну картинку."


@dataclass(eq=False)
class TooManyImagesError(BaseError):
    @property
    def message(self) -> str:
        return "Можно приложить не больше 10 картинок."


@dataclass(eq=False)
class E2EMembersChangedError(BaseError):
    @property
    def message(self) -> str:
        return "Состав чата изменился: обновите ключи участников и отправьте снова."


@dataclass(eq=False)
class E2ERequiredError(BaseError):
    @property
    def message(self) -> str:
        return "Зашифрованное сообщение можно изменить или переслать только в шифре."


@dataclass(eq=False)
class E2EKeyNotFoundError(BaseError):
    @property
    def message(self) -> str:
        return "Шифрование ещё не включено."
