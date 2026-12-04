"""Создаёт тематические сообщества и первые записи для указанного владельца."""

# Файл состоит из готовых русских текстов для сообществ, их длина не важна.
# ruff: noqa: E501, RUF001

import argparse
import asyncio
from dataclasses import dataclass

from sqlalchemy.dialects.postgresql import insert

from enums import PublicRole
from infrastructure.database import get_write_session
from infrastructure.models import Public
from infrastructure.repositories.community import CommunityRepository
from infrastructure.repositories.post import PostRepository
from infrastructure.repositories.user import UserRepository


@dataclass(frozen=True, slots=True)
class Seed:
    slug: str
    name: str
    category: str
    description: str
    posts: tuple[str, ...]


COMMUNITIES = (
    Seed(
        "memes",
        "Мемы",
        "Юмор",
        "Лучшие мемы недели: присылайте свои, смейтесь над чужими.",
        (
            "Понедельник — это когда будильник звонит раньше, чем заканчивается воскресенье.",
            "— Как дела?\n— Как у кота на подоконнике: вроде всё хорошо, но что-то упало.",
            "Тред недели: самый странный мем, который вы пересылали друзьям в три часа ночи.",
        ),
    ),
    Seed(
        "pets",
        "Котики и собаки",
        "Животные",
        "Фото и истории про наших хвостатых друзей.",
        (
            "Покажите своего питомца! Лучшая фотография недели получит закреп.",
            "Совет дня: если кот сидит на клавиатуре, значит, у вас перерыв.",
        ),
    ),
    Seed(
        "cinema",
        "Кино и сериалы",
        "Кино",
        "Что посмотреть вечером и о чём потом поспорить.",
        (
            "Что вы смотрели последним и стоит ли тратить на это вечер?",
            "Фильм, который вы готовы пересматривать каждый год? Пишите в комментариях.",
        ),
    ),
    Seed(
        "games",
        "Игры",
        "Игры",
        "Обсуждаем игры, ищем компанию и делимся прохождениями.",
        (
            "Ищем напарников для кооператива на выходных. Кто в деле?",
            "Игра, в которую вы готовы вернуться через десять лет?",
        ),
    ),
    Seed(
        "music",
        "Музыка",
        "Музыка",
        "Плейлисты, новые релизы и старые любимые альбомы.",
        (
            "Скиньте трек, который сегодня на повторе.",
            "Какой альбом вы можете слушать от первой до последней песни?",
        ),
    ),
    Seed(
        "travel",
        "Путешествия",
        "Путешествия",
        "Маршруты, лайфхаки и впечатления из поездок.",
        (
            "Самое неожиданное место, где вам понравилось больше, чем в знаменитом?",
            "Собираем идеи для поездки на выходные в пределах трёх часов пути.",
        ),
    ),
    Seed(
        "food",
        "Еда и рецепты",
        "Еда",
        "Простые рецепты и находки для кухни.",
        (
            "Рецепт на вечер: что приготовить из того, что есть в холодильнике?",
            "Ваше фирменное блюдо за пятнадцать минут?",
        ),
    ),
)


async def provision(username: str) -> str:
    async with get_write_session() as session:
        owner = await UserRepository(session).get_user_by_username(username)
        if owner is None:
            return "Указанный аккаунт не найден."
        communities = CommunityRepository(session)
        posts = PostRepository(session)
        for seed in COMMUNITIES:
            await session.execute(
                insert(Public)
                .values(
                    owner_id=owner.id,
                    slug=seed.slug,
                    name=seed.name,
                    category=seed.category,
                    description=seed.description,
                )
                .on_conflict_do_nothing(index_elements=[Public.slug])
            )
            public = await communities.public_by_slug(seed.slug, lock=True)
            if public.owner_id != owner.id:
                continue
            await communities.add_member(public.id, owner.id, PublicRole.OWNER)
            public.members_count, _ = await communities.subscription(
                public.id, owner.id
            )
            if public.posts_count:
                continue
            for content in reversed(seed.posts):
                await posts.create(owner.id, content, public_id=public.id)
                public.posts_count += 1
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
