"""Читает и меняет отношения пользователей в рамках транзакции."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, case, func, or_, select
from sqlalchemy.orm import aliased

from enums import RelationStatus
from infrastructure.base import BaseRepository
from infrastructure.models import User, UserRelation

active_statuses = (
    RelationStatus.FRIEND,
    RelationStatus.BLOCKED,
    RelationStatus.PENDING,
)


def peer_id(user_id: UUID) -> ColumnElement[UUID]:
    return case(
        (UserRelation.user_id == user_id, UserRelation.target_user_id),
        else_=UserRelation.user_id,
    )


def friend_peer_ids(user_id: UUID) -> Select[tuple[UUID]]:
    peer = peer_id(user_id)
    blocked = aliased(UserRelation)
    return select(peer).where(
        or_(UserRelation.user_id == user_id, UserRelation.target_user_id == user_id),
        UserRelation.status == RelationStatus.FRIEND,
        ~select(blocked.id)
        .where(
            blocked.status == RelationStatus.BLOCKED,
            or_(
                and_(blocked.user_id == user_id, blocked.target_user_id == peer),
                and_(blocked.user_id == peer, blocked.target_user_id == user_id),
            ),
        )
        .exists(),
    )


class UserRelationRepository(BaseRepository[UserRelation]):
    model = UserRelation

    async def lock_pair(self, viewer: UUID, peer: UUID) -> None:
        low, high = sorted((viewer, peer))
        await self.session.execute(
            select(
                func.pg_advisory_xact_lock(
                    func.hashtextextended(f"friends:{low}:{high}", 0)
                )
            )
        )

    async def pair(self, viewer: UUID, peer: UUID) -> Sequence[UserRelation]:
        rows = await self.session.scalars(
            select(UserRelation)
            .where(
                or_(
                    and_(
                        UserRelation.user_id == viewer,
                        UserRelation.target_user_id == peer,
                    ),
                    and_(
                        UserRelation.user_id == peer,
                        UserRelation.target_user_id == viewer,
                    ),
                )
            )
            .order_by(UserRelation.id)
        )
        return rows.all()

    async def list_people(
        self, viewer: UUID, peers: Sequence[UUID] | None = None
    ) -> Sequence[tuple[UserRelation, User]]:
        other_id = peer_id(viewer)
        query = (
            select(UserRelation, User)
            .join(User, User.id == other_id)
            .where(
                or_(
                    UserRelation.user_id == viewer,
                    UserRelation.target_user_id == viewer,
                ),
                UserRelation.status.in_(active_statuses),
            )
            .order_by(UserRelation.id)
        )
        if peers is not None:
            query = query.where(other_id.in_(peers))
        return (await self.session.execute(query)).tuples().all()

    async def request_friendship(self, viewer: UUID, peer: UUID) -> UserRelation:
        return await self._create_with_object(
            UserRelation(
                user_id=viewer, target_user_id=peer, status=RelationStatus.PENDING
            )
        )

    async def accept(self, relation: UserRelation) -> None:
        relation.status = RelationStatus.FRIEND
        await self.session.flush()

    async def remove(self, relations: Sequence[UserRelation]) -> None:
        for relation in relations:
            await self.session.delete(relation)
        await self.session.flush()
