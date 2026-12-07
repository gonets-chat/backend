"""Создаёт тестовые аккаунты для наполнения сайта через act-as.

Запуск: `python -m make_test_users 10`. Аккаунты `bot_01`, `bot_02`… получают русские
имена и короткое описание, подтверждённую почту на `test.openverse.site` (писем не
шлём), отметку «тестовый» и случайный пароль, который нигде не показывается: от их
имени действуют по ключу act-as. Уже существующие логины пропускаются.
"""

# Скрипт командной строки: вывод через print и русские тексты здесь нормальны.
# ruff: noqa: T201, RUF001

import argparse
import asyncio
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select

from infrastructure.database import get_write_session
from infrastructure.models import User
from utils import hash_password

EMAIL_DOMAIN = "test.openverse.site"
MAX_USERS = 99

# Имя, фамилия и описание; фамилии уже в нужном роде.
PEOPLE = (
    ("Анна", "Смирнова", "Люблю прогулки по городу и хороший кофе."),
    ("Иван", "Петров", "Играю на гитаре, собираю пластинки."),
    ("Мария", "Кузнецова", "Фотографирую закаты и котов."),
    ("Дмитрий", "Соколов", "Разработчик. Пишу код, читаю фантастику."),
    ("Екатерина", "Попова", "Пеку пироги и делюсь рецептами."),
    ("Алексей", "Лебедев", "Велосипед, горы, походы."),
    ("Ольга", "Козлова", "Учусь рисовать, хожу в театр."),
    ("Сергей", "Новиков", "Смотрю кино и спорю о нём."),
    ("Наталья", "Морозова", "Путешествую и пишу заметки о поездках."),
    ("Андрей", "Волков", "Футбол по выходным, книги по вечерам."),
    ("Юлия", "Павлова", "Танцую, слушаю джаз."),
    ("Михаил", "Семёнов", "Собираю мемы на все случаи жизни."),
    ("Татьяна", "Голубева", "Выращиваю цветы на балконе."),
    ("Павел", "Виноградов", "Играю в настольные игры, ищу компанию."),
    ("Елена", "Богданова", "Йога и чай с мятой."),
    ("Николай", "Воробьёв", "Рыбалка и старые фильмы."),
    ("Светлана", "Фёдорова", "Читаю детективы, вяжу свитера."),
    ("Артём", "Михайлов", "Студент, увлекаюсь астрономией."),
    ("Ксения", "Беляева", "Готовлю, путешествую, смеюсь."),
    ("Владимир", "Тарасов", "Чиню всё, что сломалось."),
)


@dataclass(frozen=True, slots=True)
class Planned:
    username: str
    email: str
    first_name: str
    second_name: str
    bio: str


def plan(count: int, prefix: str) -> list[Planned]:
    """Who would be made: logins numbered from 01, names taken round from the list."""
    return [
        Planned(
            username=f"{prefix}_{number:02d}",
            email=f"{prefix}_{number:02d}@{EMAIL_DOMAIN}",
            first_name=PEOPLE[(number - 1) % len(PEOPLE)][0],
            second_name=PEOPLE[(number - 1) % len(PEOPLE)][1],
            bio=PEOPLE[(number - 1) % len(PEOPLE)][2],
        )
        for number in range(1, count + 1)
    ]


async def create(count: int, prefix: str) -> tuple[list[str], list[str]]:
    """The logins made now and those that were there already."""
    planned = plan(count, prefix)
    async with get_write_session() as session:
        rows = await session.execute(
            select(User.username, User.email).where(
                or_(
                    User.username.in_([item.username for item in planned]),
                    User.email.in_([item.email for item in planned]),
                )
            )
        )
        found = list(rows.tuples())
        taken_names = {username for username, _ in found}
        taken_emails = {email for _, email in found}
        taken = sorted(
            item.username
            for item in planned
            if item.username in taken_names or item.email in taken_emails
        )
        made = []
        for item in planned:
            if item.username in taken:
                continue
            session.add(
                User(
                    username=item.username,
                    email=item.email,
                    first_name=item.first_name,
                    second_name=item.second_name,
                    bio=item.bio,
                    hashed_password=hash_password(secrets.token_urlsafe(24)),
                    email_verified_at=datetime.now(UTC),
                    is_test=True,
                )
            )
            made.append(item.username)
    return made, taken


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "count", type=int, help=f"Сколько аккаунтов, от 1 до {MAX_USERS}"
    )
    parser.add_argument(
        "--prefix", default="bot", help="Начало логина (по умолчанию bot)"
    )
    args = parser.parse_args()
    if not 1 <= args.count <= MAX_USERS:
        parser.exit(1, f"Число аккаунтов должно быть от 1 до {MAX_USERS}.\n")
    if not args.prefix.isascii() or not args.prefix.replace("_", "").isalnum():
        parser.exit(1, "Начало логина: латинские буквы, цифры и подчёркивание.\n")
    made, existing = asyncio.run(create(args.count, args.prefix))
    if made:
        print("Созданы тестовые аккаунты: " + ", ".join(made))
    if existing:
        print("Уже были, пропущены: " + ", ".join(existing))
    print("Действовать от их имени — по ключу act-as (см. ACT_AS.md).")


if __name__ == "__main__":
    main()
