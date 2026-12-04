"""Создаёт официальное сообщество Гонца для указанного владельца."""

import argparse
import asyncio

from enums import PublicRole
from infrastructure.database import get_write_session
from infrastructure.repositories.community import CommunityRepository
from infrastructure.repositories.user import UserRepository


async def provision(username: str) -> str:
    async with get_write_session() as session:
        owner = await UserRepository(session).get_user_by_username(username)
        if owner is None:
            return "Указанный аккаунт не найден."
        communities = CommunityRepository(session)
        public = await communities.provision_gonets(owner.id)
        if public.owner_id != owner.id:
            return "Сообщество уже принадлежит другому аккаунту."
        await communities.add_member(public.id, owner.id, PublicRole.OWNER)
        public.members_count, _ = await communities.subscription(public.id, owner.id)
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("owner", help="Логин существующего владельца")
    args = parser.parse_args()
    error = asyncio.run(provision(args.owner))
    if error:
        parser.exit(1, error + "\n")


if __name__ == "__main__":
    main()
