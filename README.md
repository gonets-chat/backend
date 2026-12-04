# OpenVerse backend

Все команды выполняются из каталога `backend`.

## Установка

~~~powershell
poetry install
~~~

## Запуск API

~~~powershell
poetry run uvicorn main:app --app-dir src --host 0.0.0.0 --reload --port 8000
~~~

## Запуск Taskiq worker

~~~powershell
poetry run taskiq worker --app-dir src workers.taskiq.tasks:broker
~~~

## Миграции

Создать миграцию:

~~~powershell
poetry run alembic revision --autogenerate -m "add user names"
~~~

Проверить состояние миграций:

~~~powershell
poetry run alembic current
poetry run alembic heads
~~~

Применить миграции:

~~~powershell
poetry run alembic upgrade head
~~~

## Тесты

~~~powershell
poetry run pytest
~~~

## Официальное сообщество «Гонец»

После применения миграций из каталога `backend` выполните команду с логином
существующего аккаунта, который будет публиковать новости сообщества.

```sh
PYTHONPATH=src poetry run python -m provision_gonets owner_username
```

Команда создаёт сообщество по адресу `/communities/gonets`. Её можно повторить
для того же владельца. До создания сообщества по этому адресу доступна демостраница.

## Сессии и ограничения частоты

После обновления с версии со старыми JWT пользователям потребуется один раз
войти заново. Сервер хранит хеш актуального refresh-токена и отзывает текущую
сессию при выходе. Для локальной и серверной установки используется имеющаяся
таблица `user_sessions`.

По умолчанию вход ограничен 40 попытками с одного IP и 8 с одной пары
IP и логина за минуту. WebSocket принимает до 60 команд пользователя за
10 секунд. Настройки `LOGIN_ATTEMPTS_PER_IP`, `LOGIN_ATTEMPTS_PER_IDENTITY`
и `WS_COMMANDS_PER_WINDOW` задаются в окружении backend. Счётчики хранятся
в Redis.
