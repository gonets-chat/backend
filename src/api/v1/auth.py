"""Открывает вход, регистрацию и обновление серверных сессий."""

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from api.dependencies import (
    AuthServiceDep,
    EmailServiceDep,
    EmailVerificationDep,
    RateLimiterDep,
    UserServiceDep,
    VerifyAccessTokenDep,
)
from config import settings
from dto.user import (
    CodeResend,
    RegistrationResponse,
    UserCreate,
    UserLogin,
    UserResponse,
    VerificationCode,
)
from exc import InvalidVerificationCodeError
from infrastructure.email.service import EmailService
from infrastructure.rate_limit import RateLimiter
from logic.services.auth import ACCESS_LIFETIME, REFRESH_LIFETIME
from logic.services.email_verification import EmailVerificationService, email_hint
from socket_app.connection_manager import connection_manager
from tokens import JwtTokens

auth_router = APIRouter(prefix="/auth", tags=["Auth"])


def _set_cookies(response: Response, tokens: JwtTokens) -> None:
    for name, token, lifetime in (
        ("access_token", tokens.access_token, ACCESS_LIFETIME),
        ("refresh_token", tokens.refresh_token, REFRESH_LIFETIME),
    ):
        response.set_cookie(
            key=name,
            value=token,
            httponly=True,
            secure=not settings.DEBUG,
            samesite="lax",
            max_age=int(lifetime.total_seconds()),
            path="/",
        )


async def _send_code(
    user: UserResponse,
    verification: EmailVerificationService,
    mailer: EmailService,
    limiter: RateLimiter,
    tasks: BackgroundTasks,
) -> None:
    """Отправляет новый код, если не превышены паузы между письмами."""
    try:
        for bucket, limit, window in (
            ("email-code-cooldown", 1, settings.EMAIL_RESEND_COOLDOWN_SECONDS),
            ("email-code-hour", settings.EMAIL_SENDS_PER_HOUR, 3600),
        ):
            if await limiter.consume(bucket, str(user.id), limit=limit, window=window):
                return
        code = await verification.issue(user.id)
    except RedisError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Подтверждение временно недоступно."
        ) from exc
    tasks.add_task(mailer.send_verification_code, user.email, code)


@auth_router.post(
    "/register", summary="Регистрация нового пользователя", status_code=201
)
async def register(  # noqa: PLR0913
    user: UserCreate,
    user_service: UserServiceDep,
    verification: EmailVerificationDep,
    mailer: EmailServiceDep,
    limiter: RateLimiterDep,
    tasks: BackgroundTasks,
) -> RegistrationResponse:
    created = await user_service.register_user(user)
    await _send_code(created, verification, mailer, limiter, tasks)
    return RegistrationResponse(email_hint=email_hint(created.email))


@auth_router.post("/verify-email", summary="Подтвердить почту кодом из письма")
async def verify_email(  # noqa: PLR0913
    data: VerificationCode,
    request: Request,
    response: Response,
    user_service: UserServiceDep,
    auth_service: AuthServiceDep,
    verification: EmailVerificationDep,
    limiter: RateLimiterDep,
) -> dict[str, str]:
    ip = request.client.host if request.client else "unknown"
    identifier = (data.username or data.email or "").strip().casefold()
    try:
        wait = await limiter.consume(
            "verify-identity",
            f"{ip}:{identifier}",
            limit=settings.LOGIN_ATTEMPTS_PER_IDENTITY,
            window=60,
        )
        if wait:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Слишком много попыток. Подождите немного.",
                headers={"Retry-After": str(wait)},
            )
        user = await user_service.find_for_verification(data.username, data.email)
        if user is None:
            raise InvalidVerificationCodeError
        await verification.verify(user.id, data.code)
    except RedisError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Подтверждение временно недоступно."
        ) from exc
    user = await user_service.confirm_email(user.id)
    _set_cookies(response, await auth_service.authorization(user))
    return {"message": "Почта подтверждена", "user_id": str(user.id)}


@auth_router.post(
    "/resend-code",
    summary="Отправить код ещё раз",
    status_code=status.HTTP_202_ACCEPTED,
)
async def resend_code(  # noqa: PLR0913
    data: CodeResend,
    user_service: UserServiceDep,
    verification: EmailVerificationDep,
    mailer: EmailServiceDep,
    limiter: RateLimiterDep,
    tasks: BackgroundTasks,
) -> None:
    """Ответ одинаков для любого логина, чтобы не раскрывать, есть ли аккаунт."""
    user = await user_service.find_for_verification(data.username, data.email)
    if user is not None and user.email_verified_at is None:
        await _send_code(user, verification, mailer, limiter, tasks)


@auth_router.get("/session", status_code=status.HTTP_204_NO_CONTENT)
async def session_status(_token: VerifyAccessTokenDep) -> None:
    """Подтверждает, что текущий access-токен действует."""


@auth_router.post("/login", summary="Авторизация пользователя", response_model=None)
async def login(  # noqa: PLR0913
    credentials: UserLogin,
    auth_service: AuthServiceDep,
    response: Response,
    request: Request,
    limiter: RateLimiterDep,
    verification: EmailVerificationDep,
    mailer: EmailServiceDep,
    tasks: BackgroundTasks,
) -> dict[str, str] | JSONResponse:
    ip = request.client.host if request.client else "unknown"
    identifier = (credentials.username or credentials.email or "").strip().casefold()
    try:
        for bucket, key, limit in (
            ("login-ip", ip, settings.LOGIN_ATTEMPTS_PER_IP),
            (
                "login-identity",
                f"{ip}:{identifier}",
                settings.LOGIN_ATTEMPTS_PER_IDENTITY,
            ),
        ):
            wait = await limiter.consume(bucket, key, limit=limit, window=60)
            if wait:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "Слишком много попыток входа.",
                    headers={"Retry-After": str(wait)},
                )
    except RedisError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Вход временно недоступен."
        ) from exc

    user = await auth_service.authenticate(credentials)
    if user.email_verified_at is None:
        # Пароль верный, но почту не подтвердили: сессию не открываем, шлём код.
        await _send_code(user, verification, mailer, limiter, tasks)
        return JSONResponse(
            {"detail": "email_not_verified", "email_hint": email_hint(user.email)},
            status_code=status.HTTP_403_FORBIDDEN,
            background=tasks,
        )
    _set_cookies(response, await auth_service.authorization(user))
    return {"message": "Успешный вход", "user_id": str(user.id)}


@auth_router.post("/logout", summary="Выйти из аккаунта")
async def logout(
    response: Response,
    request: Request,
    auth_service: AuthServiceDep,
    tasks: BackgroundTasks,
) -> None:
    revoked = await auth_service.revoke_session(
        request.cookies.get("access_token"), request.cookies.get("refresh_token")
    )
    if revoked is not None:
        tasks.add_task(connection_manager.close_session, *revoked)
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/")


@auth_router.post("/refresh", summary="Обновить токены")
async def refresh_token(
    request: Request, auth_service: AuthServiceDep, response: Response
) -> dict[str, str]:
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Требуется refresh-токен.")
    _set_cookies(response, await auth_service.refresh_tokens(token))
    return {"message": "Токены обновлены"}
