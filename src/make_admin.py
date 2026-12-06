"""Выдаёт или снимает права администратора по логину: `python make_admin.py имя`."""

# Скрипт командной строки: вывод через print нормален.
# ruff: noqa: T201

import argparse
import asyncio
import sys

from sqlalchemy import select

from infrastructure.database import get_write_session
from infrastructure.models import User


async def main(username: str, *, revoke: bool) -> None:
    async with get_write_session() as session:
        user = await session.scalar(select(User).where(User.username == username))
        if user is None:
            sys.exit(f"Пользователь {username} не найден.")
        user.is_admin = not revoke
    print(f"{username}: is_admin = {not revoke}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("--revoke", action="store_true", help="снять права")
    args = parser.parse_args()
    asyncio.run(main(args.username, revoke=args.revoke))
