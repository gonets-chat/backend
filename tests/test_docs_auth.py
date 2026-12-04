# ruff: noqa: S101, S105, S106, PLR2004
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response

from api.dependencies import get_rate_limiter
from api.docs import COOKIE, docs_router
from config import settings
from utils import hash_password

PASSWORD = "docs-admin-password"


class AllowAll:
    async def consume(self, *_args: object, **_kwargs: object) -> int:
        return 0

    async def close(self) -> None:
        return None


class BlockAll(AllowAll):
    async def consume(self, *_args: object, **_kwargs: object) -> int:
        return 30


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DOCS_ADMIN_USERNAME", "root-admin")
    monkeypatch.setattr(settings, "DOCS_ADMIN_PASSWORD_HASH", hash_password(PASSWORD))


@pytest.fixture
def client(configured: None) -> Iterator[TestClient]:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(docs_router)
    app.dependency_overrides[get_rate_limiter] = AllowAll
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


def sign_in(
    client: TestClient, username: str = "root-admin", password: str = PASSWORD
) -> Response:
    return client.post("/docs/login", data={"username": username, "password": password})


@pytest.mark.parametrize("path", ["/docs", "/redoc"])
def test_pages_send_visitors_to_the_login_form(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 303
    assert response.headers["location"] == f"/docs/login?next={path}"


def test_schema_is_closed_without_login(client: TestClient) -> None:
    assert client.get("/openapi.json").status_code == 401


def test_login_form_is_shown(client: TestClient) -> None:
    response = client.get("/docs/login")

    assert response.status_code == 200
    assert 'name="password"' in response.text


def test_admin_signs_in_and_opens_docs(client: TestClient) -> None:
    response = sign_in(client)

    assert response.status_code == 303
    assert response.headers["location"] == "/docs"
    assert "httponly" in response.headers["set-cookie"].lower()
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize(
    ("username", "password"),
    [("root-admin", "wrong"), ("someone-else", PASSWORD), ("", "")],
)
def test_wrong_credentials_do_not_sign_in(
    client: TestClient, username: str, password: str
) -> None:
    response = sign_in(client, username, password)

    assert response.status_code == 401
    assert COOKIE not in response.headers.get("set-cookie", "")
    assert client.get("/openapi.json").status_code == 401


def test_forged_cookie_is_rejected(client: TestClient) -> None:
    client.cookies.set(COOKIE, "not-a-token")

    assert client.get("/openapi.json").status_code == 401


def test_logout_closes_the_docs_again(client: TestClient) -> None:
    sign_in(client)
    client.post("/docs/logout")

    assert client.get("/openapi.json").status_code == 401


def test_redirect_target_cannot_leave_the_docs(client: TestClient) -> None:
    response = client.post(
        "/docs/login",
        data={"username": "root-admin", "password": PASSWORD, "next": "//evil.example"},
    )

    assert response.headers["location"] == "/docs"


def test_docs_are_closed_for_everyone_until_an_admin_is_configured(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    sign_in(client)
    monkeypatch.setattr(settings, "DOCS_ADMIN_PASSWORD_HASH", "")

    assert client.get("/docs").status_code == 404
    assert client.get("/docs/login").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_too_many_attempts_are_throttled(client: TestClient) -> None:
    client.app.dependency_overrides[get_rate_limiter] = BlockAll

    response = sign_in(client)

    assert response.status_code == 429
    assert COOKIE not in response.headers.get("set-cookie", "")
