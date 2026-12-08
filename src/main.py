"""Точка входа: собирает FastAPI-приложение из HTTP- и WebSocket-роутеров."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.docs import docs_router
from api.exception_handlers import setup_exception_handlers
from api.v1.act_as import act_as_router
from api.v1.admin import admin_router
from api.v1.attachments import attachment_router
from api.v1.auth import auth_router
from api.v1.chat import chat_router
from api.v1.community import community_router
from api.v1.e2e import e2e_router
from api.v1.feed import feed_router
from api.v1.friends import friends_router
from api.v1.user import user_router
from config import settings
from infrastructure.rate_limit import rate_limiter
from socket_app.endpoint import websocket_router
from socket_app.presence_manager import presence_manager
from workers.taskiq.base import broker

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    await broker.startup()
    yield
    await presence_manager.shutdown()
    await rate_limiter.close()
    await broker.shutdown()


# Frontend в разработке ходит через прокси Vite (тот же origin);
# прямые запросы от dev-сервера разрешены для отладки.
origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    lifespan=lifespan,
    # Документацию отдаёт api.docs: только после входа админа.
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
setup_exception_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(docs_router)
app.include_router(friends_router)
app.include_router(user_router)
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(attachment_router)
app.include_router(e2e_router)
app.include_router(feed_router)
app.include_router(community_router)
# Before the admin router: its own key, not an admin's login, guards these paths.
app.include_router(act_as_router)
app.include_router(admin_router)
app.include_router(websocket_router)


@app.get("/health", include_in_schema=False)
async def health() -> dict[str, str]:
    """Проверка живости для контейнера: без входа и без обращения к базе."""
    return {"status": "ok"}
