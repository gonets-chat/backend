"""Спрашивает имя и пароль админа документации и печатает строки для `.env`."""

# Скрипт командной строки: вывод через print и русские тексты здесь нормальны.
# ruff: noqa: T201, RUF001, RUF003

import getpass
import sys

from utils import hash_password

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_BYTES = 72


def main() -> None:
    username = input("Имя админа документации: ").strip()
    if not username:
        sys.exit("Имя не может быть пустым.")
    password = getpass.getpass("Пароль (не короче 12 символов): ")
    if len(password) < MIN_PASSWORD_LENGTH or getpass.getpass("Ещё раз: ") != password:
        sys.exit("Пароль слишком короткий или повторён неверно.")
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        sys.exit("Пароль длиннее 72 байт: сократите его.")
    print("\nДобавьте в backend/.env и перезапустите бэкенд:\n")
    print(f"DOCS_ADMIN_USERNAME={username}")
    # Кавычки нужны: в хеше есть символ `$`, а `.env` иначе читает его как переменную.
    print(f"DOCS_ADMIN_PASSWORD_HASH='{hash_password(password)}'")


if __name__ == "__main__":
    main()
