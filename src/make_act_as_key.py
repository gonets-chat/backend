"""Создаёт ключ для /admin/act-as и печатает строки для `.env`.

Сам ключ показывается один раз: его получает программа или нейросеть, которая наполняет
сайт от имени тестовых аккаунтов. В `.env` попадает только его хеш.
"""

# Скрипт командной строки: вывод через print и русские тексты здесь нормальны.
# ruff: noqa: T201, RUF001

import secrets
from hashlib import sha256


def main() -> None:
    key = secrets.token_urlsafe(32)
    print("Ключ для заголовка X-Act-As-Key (больше он не покажется):\n")
    print(f"  {key}\n")
    print("Добавьте в .env и перезапустите бэкенд:\n")
    print("ACT_AS_ENABLED=true")
    print(f"ACT_AS_KEY_SHA256={sha256(key.encode()).hexdigest()}")
    print("\nПосле наполнения поставьте ACT_AS_ENABLED=false:")
    print("все выданные токены сразу перестанут работать.")


if __name__ == "__main__":
    main()
