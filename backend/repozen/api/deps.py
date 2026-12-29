"""Shared FastAPI dependencies."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from repozen.config import Settings, get_settings
from repozen.db import get_db
from repozen.errors import rate_limited, unauthorized
from repozen.models import AuthSession, User
from repozen.security import rate_limiter
from repozen.services.auth import get_session


@dataclass
class AuthContext:
    user: User
    session: AuthSession


def client_ip(request: Request) -> str:
    # Only trust the direct peer unless a trusted reverse proxy is configured.
    return request.client.host if request.client else "unknown"


def get_auth_context(request: Request, db: Session = Depends(get_db)) -> AuthContext:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise unauthorized()
    result = get_session(db, token)
    if not result:
        raise unauthorized("Your session has expired. Please sign in again.")
    session, user = result
    return AuthContext(user=user, session=session)


def get_current_user(context: AuthContext = Depends(get_auth_context)) -> User:
    return context.user


def get_current_session(context: AuthContext = Depends(get_auth_context)) -> AuthSession:
    return context.session


def settings_dep() -> Settings:
    return get_settings()


def enforce_rate_limit(
    request: Request, bucket: str, limit: int | None = None, window: int | None = None
) -> None:
    settings = get_settings()
    allowed, retry_after = rate_limiter.check(
        f"{bucket}:{client_ip(request)}",
        limit or settings.api_rate_limit,
        window or settings.api_rate_window_seconds,
    )
    if not allowed:
        raise rate_limited(retry_after)


def enforce_login_rate_limit(request: Request, email: str) -> None:
    settings = get_settings()
    account_allowed, account_retry_after = rate_limiter.check(
        f"login:account:{email.lower()}",
        settings.login_rate_limit,
        settings.login_rate_window_seconds,
    )
    ip_allowed, ip_retry_after = rate_limiter.check(
        f"login:ip:{client_ip(request)}",
        settings.login_ip_rate_limit,
        settings.login_ip_rate_window_seconds,
    )
    if not account_allowed or not ip_allowed:
        raise rate_limited(max(account_retry_after, ip_retry_after))
