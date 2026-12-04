"""Предоставляет доступ к учётным записям и поиску людей."""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select, tuple_

from dto.friends import PeopleSearch
from dto.user import UserCreate, UserUpdate
from infrastructure.base import BaseRepository
from infrastructure.exceptions import UserNotFoundError
from infrastructure.models import User, UserAvatar
from utils import hash_password


class UserRepository(BaseRepository[User]):
    model = User

    async def create(self, obj: UserCreate) -> User:
        user = User(
            username=obj.username,
            email=obj.email,
            first_name=obj.first_name,
            second_name=obj.second_name,
            hashed_password=hash_password(obj.password),
            avatar_url=obj.avatar_url,
        )
        return await self._create_with_object(obj=user)

    async def get_by_email(self, email: str) -> User | None:
        return await self._get_one_or_none(User.email == email)

    async def restart_registration(self, user: User, obj: UserCreate) -> User:
        """Заново заполняет неподтверждённую регистрацию тем же адресом почты."""
        user.username = obj.username
        user.first_name = obj.first_name
        user.second_name = obj.second_name
        user.hashed_password = hash_password(obj.password)
        user.avatar_url = obj.avatar_url
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def mark_email_verified(self, user_id: UUID) -> User:
        user = await self.get_by_id(user_id)
        if not user:
            raise UserNotFoundError(user_id=user_id)
        user.email_verified_at = datetime.now(UTC)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def update(self, obj_id: UUID, obj_in: UserUpdate) -> User:
        user = await self.get_by_id(obj_id)

        if not user:
            raise UserNotFoundError(user_id=obj_id)

        if obj_in.username:
            user.username = obj_in.username

        if obj_in.email:
            user.email = obj_in.email

        if obj_in.avatar_url:
            user.avatar_url = obj_in.avatar_url

        if obj_in.password:
            user.hashed_password = hash_password(obj_in.password)

        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def update_profile(
        self, user_id: UUID, changes: dict[str, str | None]
    ) -> User:
        user = await self.get_by_id(user_id)
        if not user:
            raise UserNotFoundError(user_id=user_id)
        for field, value in changes.items():
            setattr(user, field, value)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def set_email(self, user_id: UUID, email: str) -> None:
        user = await self.get_by_id(user_id)
        if not user:
            raise UserNotFoundError(user_id=user_id)
        user.email = email
        await self.session.flush()

    async def set_password(self, user_id: UUID, password: str) -> None:
        user = await self.get_by_id(user_id)
        if not user:
            raise UserNotFoundError(user_id=user_id)
        user.hashed_password = hash_password(password)
        await self.session.flush()

    async def set_avatar(
        self, user_id: UUID, media_type: str, content: bytes, url: str
    ) -> None:
        user = await self.get_by_id(user_id)
        if not user:
            raise UserNotFoundError(user_id=user_id)
        avatar = await self.session.get(UserAvatar, user_id)
        if avatar is None:
            self.session.add(
                UserAvatar(user_id=user_id, media_type=media_type, content=content)
            )
        else:
            avatar.media_type = media_type
            avatar.content = content
        user.avatar_url = url
        await self.session.flush()

    async def remove_avatar(self, user_id: UUID) -> None:
        user = await self.get_by_id(user_id)
        if not user:
            raise UserNotFoundError(user_id=user_id)
        avatar = await self.session.get(UserAvatar, user_id)
        if avatar is not None:
            await self.session.delete(avatar)
        user.avatar_url = None
        await self.session.flush()

    async def existing_ids(self, user_ids: Sequence[UUID]) -> set[UUID]:
        result = await self.session.execute(
            select(User.id).where(User.id.in_(user_ids))
        )
        return set(result.scalars())

    async def touch_last_seen(self, user_id: UUID) -> datetime | None:
        user = await self.get_by_id(user_id)
        if user is None:
            return None
        user.last_seen_at = datetime.now(UTC)
        await self.session.flush()
        return user.last_seen_at

    async def get_avatar(self, user_id: UUID) -> UserAvatar | None:
        return await self.session.get(UserAvatar, user_id)

    async def delete(self, obj_id: UUID) -> None:
        user = await self.get_by_id(obj_id)

        if not user:
            raise UserNotFoundError(user_id=obj_id)

        await self.session.delete(user)
        await self.session.flush()

    async def get_user_by_email(self, email: str) -> User | None:
        return await self._get_one_or_none(User.email == email)

    async def get_user_by_username(self, username: str) -> User | None:
        return await self._get_one_or_none(User.username == username)

    async def get_user_by_username_or_email(
        self,
        username: str | None = None,
        email: str | None = None,
    ) -> User | None:
        conditions = []

        if username:
            conditions.append(User.username == username)

        if email:
            conditions.append(User.email == email)

        if not conditions:
            return None

        return await self._get_one_or_none(*conditions)

    async def get_all_users(self, user_id: UUID) -> Sequence[User]:
        result = await self.session.execute(select(User).where(User.id != user_id))
        return result.scalars().all()

    async def search_people(self, viewer: UUID, search: PeopleSearch) -> Sequence[User]:
        primary, secondary = (
            (User.second_name, User.first_name)
            if search.sort_by == "surname"
            else (User.first_name, User.second_name)
        )
        sort_key = func.lower(func.concat(primary, " ", secondary))
        stmt = (
            select(User)
            .where(User.id != viewer)
            .order_by(sort_key, User.id)
            .limit(search.limit + 1)
        )
        if search.after is not None:
            cursor = (
                select(sort_key, User.id).where(User.id == search.after).correlate(None)
            )
            stmt = stmt.where(tuple_(sort_key, User.id) > cursor.scalar_subquery())
        if search.with_photo:
            stmt = stmt.where(User.avatar_url.is_not(None), User.avatar_url != "")
        query = search.q
        if query.startswith("@"):
            stmt = stmt.where(
                func.lower(User.username).contains(query[1:].lower(), autoescape=True)
            )
        elif query:
            for part in query.lower().split():
                stmt = stmt.where(
                    or_(
                        func.lower(User.first_name).contains(part, autoescape=True),
                        func.lower(User.second_name).contains(part, autoescape=True),
                        func.lower(User.username).contains(part, autoescape=True),
                    )
                )
        return (await self.session.scalars(stmt)).all()
