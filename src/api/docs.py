"""Закрывает документацию API формой входа: заходит только один админ из настроек."""

# ruff: noqa: E501

from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from html import escape
from typing import Annotated

import bcrypt
import jwt
from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from redis.exceptions import RedisError

from api.dependencies import RateLimiterDep
from config import settings

docs_router = APIRouter(include_in_schema=False)

COOKIE = "docs_session"
AUDIENCE = "openverse-docs"
LOGIN_PATH = "/docs/login"
PAGES = {"/docs", "/redoc"}
# Хеш для неизвестного имени: проверка пароля занимает столько же, сколько для настоящего.
_DUMMY_HASH = bcrypt.hashpw(b"unused", bcrypt.gensalt())


def docs_enabled() -> bool:
    return bool(settings.DOCS_ADMIN_USERNAME and settings.DOCS_ADMIN_PASSWORD_HASH)


def check_credentials(username: str, password: str) -> bool:
    """Верно ли имя и пароль админа; время ответа не выдаёт, какая часть неверна."""
    expected = settings.DOCS_ADMIN_PASSWORD_HASH.encode()
    try:
        password_ok = bcrypt.checkpw(password.encode()[:72], expected)
    except ValueError:
        password_ok = False
    bcrypt.checkpw(b"unused", _DUMMY_HASH)
    name_ok = compare_digest(username.encode(), settings.DOCS_ADMIN_USERNAME.encode())
    return password_ok and name_ok


def issue_session() -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": settings.DOCS_ADMIN_USERNAME,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + timedelta(hours=settings.DOCS_SESSION_HOURS),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def has_session(request: Request) -> bool:
    token = request.cookies.get(COOKIE)
    if not token or not docs_enabled():
        return False
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            audience=AUDIENCE,
        )
    except jwt.InvalidTokenError:
        return False
    return compare_digest(
        str(payload.get("sub", "")).encode(), settings.DOCS_ADMIN_USERNAME.encode()
    )


def require_docs_enabled() -> None:
    if not docs_enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND)


def require_admin_page(request: Request) -> None:
    """Страница документации: без входа отправляет на форму."""
    if not has_session(request):
        target = request.url.path if request.url.path in PAGES else "/docs"
        raise HTTPException(
            status.HTTP_303_SEE_OTHER,
            headers={"Location": f"{LOGIN_PATH}?next={target}"},
        )


def require_admin_api(request: Request) -> None:
    if not has_session(request):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется вход админа.")


def _page(body: str) -> str:
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>OpenVerse — документация API</title>
<style>
  body {{ margin: 0; min-height: 100dvh; display: grid; place-items: center;
    font: 16px/1.4 system-ui, sans-serif; background: Canvas; color: CanvasText; }}
  form {{ width: min(22rem, 100% - 2rem); display: grid; gap: .875rem; padding: 1.75rem;
    border: 1px solid color-mix(in srgb, CanvasText 18%, transparent); border-radius: 1.25rem; }}
  h1 {{ margin: 0; font-size: 1.375rem; }}
  p {{ margin: 0; opacity: .7; font-size: .875rem; }}
  label {{ display: grid; gap: .25rem; font-size: .8125rem; font-weight: 600; }}
  input {{ font: inherit; padding: .625rem .75rem; border-radius: .75rem; background: Field;
    border: 1px solid color-mix(in srgb, CanvasText 25%, transparent); color: FieldText; }}
  button {{ font: inherit; font-weight: 650; padding: .7rem; border: 0; border-radius: .75rem;
    background: #3390ec; color: #fff; cursor: pointer; }}
  .error {{ padding: .5rem .75rem; border-radius: .625rem; color: #8b2923; background: #fbe6e3;
    font-size: .8125rem; }}
</style></head><body>{body}</body></html>"""


def _login_form(next_path: str, error: str = "") -> HTMLResponse:
    message = f'<div class="error" role="alert">{escape(error)}</div>' if error else ""
    return HTMLResponse(
        _page(f"""<form method="post" action="{LOGIN_PATH}">
  <h1>Документация API</h1>
  <p>Вход только для администратора.</p>
  {message}
  <input type="hidden" name="next" value="{escape(next_path)}">
  <label>Имя администратора
    <input name="username" autocomplete="username" autocapitalize="none" required autofocus>
  </label>
  <label>Пароль
    <input name="password" type="password" autocomplete="current-password" required>
  </label>
  <button type="submit">Войти</button>
</form>"""),
        status_code=status.HTTP_401_UNAUTHORIZED if error else status.HTTP_200_OK,
    )


def _safe_next(value: str) -> str:
    return value if value in PAGES else "/docs"


@docs_router.get(LOGIN_PATH, dependencies=[Depends(require_docs_enabled)])
async def login_form(request: Request, next: str = "/docs") -> Response:  # noqa: A002
    if has_session(request):
        return RedirectResponse(_safe_next(next), status.HTTP_303_SEE_OTHER)
    return _login_form(_safe_next(next))


@docs_router.post(LOGIN_PATH, dependencies=[Depends(require_docs_enabled)])
async def login(
    request: Request,
    limiter: RateLimiterDep,
    username: Annotated[str, Form(max_length=100)] = "",
    password: Annotated[str, Form(max_length=200)] = "",
    next: Annotated[str, Form(max_length=20)] = "/docs",  # noqa: A002
) -> Response:
    ip = request.client.host if request.client else "unknown"
    try:
        wait = await limiter.consume("docs-login", ip, limit=5, window=60)
    except RedisError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE) from exc
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Слишком много попыток входа.",
            headers={"Retry-After": str(wait)},
        )
    if not check_credentials(username.strip(), password):
        return _login_form(_safe_next(next), "Неверное имя или пароль.")
    response = RedirectResponse(_safe_next(next), status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        COOKIE,
        issue_session(),
        max_age=settings.DOCS_SESSION_HOURS * 3600,
        httponly=True,
        secure=not settings.DEBUG,
        samesite="strict",
        path="/",
    )
    return response


@docs_router.post("/docs/logout")
async def logout() -> Response:
    response = RedirectResponse(LOGIN_PATH, status.HTTP_303_SEE_OTHER)
    response.delete_cookie(COOKIE, path="/")
    return response


@docs_router.get(
    "/docs", dependencies=[Depends(require_docs_enabled), Depends(require_admin_page)]
)
async def swagger_ui() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="/openapi.json", title=settings.APP_NAME)


@docs_router.get(
    "/redoc", dependencies=[Depends(require_docs_enabled), Depends(require_admin_page)]
)
async def redoc() -> HTMLResponse:
    return get_redoc_html(openapi_url="/openapi.json", title=settings.APP_NAME)


@docs_router.get(
    "/openapi.json",
    dependencies=[Depends(require_docs_enabled), Depends(require_admin_api)],
)
async def openapi_schema(request: Request) -> JSONResponse:
    return JSONResponse(request.app.openapi())
