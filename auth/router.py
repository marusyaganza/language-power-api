"""HTTP interface for authentication.

Handlers only translate between HTTP and `auth.service`: they read the
request, set or clear the session cookie, and map service errors to status
codes. What each operation does is documented on the service functions.
"""

from contextlib import contextmanager

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from auth import service
from auth.dependencies import get_current_user
from auth.helpers import clear_session_cookie, set_session_cookie
from auth.schemas import LoginRequest, UserCreate, UserOut
from core.database import get_db
from core.proxy_signature import client_ip
from settings import settings
from users.models import User

auth_router = APIRouter(prefix="/auth", tags=["auth"])

_STATUS_FOR_ERROR: dict[type[service.AuthError], int] = {
    service.SignupClosedError: status.HTTP_403_FORBIDDEN,
    service.SignupClosedForTodayError: status.HTTP_429_TOO_MANY_REQUESTS,
    service.EmailAlreadyRegisteredError: status.HTTP_409_CONFLICT,
    service.InvalidCredentialsError: status.HTTP_401_UNAUTHORIZED,
    service.TooManyAttemptsError: status.HTTP_429_TOO_MANY_REQUESTS,
}


@contextmanager
def _http_errors():
    """Turn an `AuthError` raised inside the block into an `HTTPException`.

    An error missing from `_STATUS_FOR_ERROR` becomes a 500, so a new error
    type added to the service is never silently reported as a client error.
    A 429 tells the client how long to wait in a `Retry-After` header.
    """
    try:
        yield
    except service.AuthError as exc:
        headers = None
        if isinstance(exc, (service.TooManyAttemptsError, service.SignupClosedForTodayError)):
            headers = {"Retry-After": str(exc.retry_after)}
        raise HTTPException(
            status_code=_STATUS_FOR_ERROR.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR),
            detail=str(exc),
            headers=headers,
        ) from exc


@auth_router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def signup(
    user_in: UserCreate,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Create an account and log in.

    403 if signups are closed, 409 if the email is taken, 429 (with
    `Retry-After`) after too many signups from this IP or from everyone, or
    when today's new accounts are all taken.
    """
    with _http_errors():
        result = await service.signup(db, user_in, client_ip=client_ip(request))
    set_session_cookie(response, result.session_id)
    return result.user


@auth_router.post("/login", response_model=UserOut)
async def login(
    credentials: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """Log in with email and password.

    401 if either is wrong, 429 (with `Retry-After`) after too many attempts
    for this email, or from this IP.
    """
    with _http_errors():
        result = await service.login(db, credentials, client_ip=client_ip(request))
    set_session_cookie(response, result.session_id)
    return result.user


@auth_router.post("/logout")
async def logout(
    response: Response,
    session_id: str | None = Cookie(default=None),
):
    """Log out. Succeeds even if there is no session to end."""
    if session_id is not None:
        await service.destroy_session(session_id)
    clear_session_cookie(response)
    return {"detail": "Logged out"}


@auth_router.get("/config")
async def auth_config(db: AsyncSession = Depends(get_db)):
    """Public settings the frontend needs before anyone is logged in.

    `signup_open_today` is false when signups are off or today's new accounts
    are all taken. `account_ttl_hours` and `searches_per_language` are the
    demo's limits, for the notice that explains them; null where they're off.
    `languages` are the languages this deployment offers: the frontend shows
    only these. `audio_engines` are the engines that can generate a word's
    audio; empty where audio generation is off. `image_search` is whether a
    word's image can be searched for. `example_generation` is whether AI can
    write example sentences, and `examples_per_language` the demo's limit on
    them; null where there is none. `texts` is whether the texts page is on,
    and `texts_ai` whether its AI help is too (a word form filled from a phrase).
    `example_translation` is whether AI can translate an example into English.
    """
    return {
        "signup_enabled": service.signups_open(),
        "signup_open_today": await service.signup_open_today(db),
        "use_mocks": service.mocks_enabled(),
        "account_ttl_hours": settings.account_ttl_hours,
        "searches_per_language": settings.searches_per_language,
        "languages": settings.enabled_languages,
        "audio_engines": settings.audio_engines,
        "image_search": bool(settings.image_search_providers),
        "example_generation": bool(settings.example_generators),
        "examples_per_language": settings.examples_per_language,
        "texts": settings.texts_enabled,
        "texts_ai": settings.texts_enabled and bool(settings.example_generators),
        "example_translation": settings.example_translation and bool(settings.example_generators),
    }


@auth_router.get("/me", response_model=UserOut)
async def get_me(current_user: User = Depends(get_current_user)):
    """Return the logged-in user."""
    return current_user
