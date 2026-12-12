"""Authentication, session lifecycle and account services."""

from __future__ import annotations

import re
import secrets
from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from repozen.config import get_settings
from repozen.db import utcnow
from repozen.errors import ApiError, bad_request, unauthorized
from repozen.models import (
    AuthSession,
    Invitation,
    PasswordResetToken,
    User,
    Workspace,
    WorkspaceMember,
)
from repozen.security import (
    hash_password,
    hash_token,
    new_opaque_token,
    redact_text,
    validate_password_strength,
    verify_password,
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Used to equalize login timing when an account does not exist.
_DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=2$c29tZXNhbHRzb21lc2FsdA"
    "$8x4pU2vH9Yc0wJm5Xy8vztQ6u1q3W7lKk0oP9sYb2mQ"
)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email_shape(email: str) -> None:
    if not _EMAIL_RE.match(email):
        raise bad_request("Enter a valid email address")


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == normalize_email(email)))


def create_user(db: Session, *, email: str, password: str, name: str = "") -> User:
    email = normalize_email(email)
    validate_email_shape(email)
    problems = validate_password_strength(password)
    if problems:
        raise bad_request(problems[0], {"password": problems})
    if find_user_by_email(db, email):
        raise ApiError(409, "email_taken", "An account with this email already exists")
    user = User(email=email, name=name.strip()[:120], password_hash=hash_password(password))
    db.add(user)
    db.flush()
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = find_user_by_email(db, email)
    if not user or not user.is_active:
        # Constant-time-ish dummy verification to reduce user enumeration timing.
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash):
        return None
    user.last_login_at = utcnow()
    return user


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    agent = request.headers.get("user-agent", "")[:255] or None
    return ip, agent


def create_session(db: Session, user: User, request: Request) -> tuple[AuthSession, str, str]:
    settings = get_settings()
    token = new_opaque_token(48)
    csrf = new_opaque_token(32)
    now = utcnow()
    session = AuthSession(
        user_id=user.id,
        token_hash=hash_token(token),
        csrf_token=csrf,
        created_at=now,
        last_used_at=now,
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
        absolute_expires_at=now + timedelta(days=settings.session_absolute_days),
        ip_address=_request_meta(request)[0],
        user_agent=_request_meta(request)[1],
    )
    db.add(session)
    db.flush()
    return session, token, csrf


def get_session(db: Session, token: str) -> tuple[AuthSession, User] | None:
    now = utcnow()
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    if not session or session.revoked_at is not None:
        return None
    if session.expires_at <= now or session.absolute_expires_at <= now:
        session.revoked_at = now
        return None
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        return None
    if (now - session.last_used_at).total_seconds() > 300:
        session.last_used_at = now
        session.expires_at = min(
            now + timedelta(hours=get_settings().session_ttl_hours), session.absolute_expires_at
        )
    return session, user


def revoke_session(db: Session, session: AuthSession) -> None:
    session.revoked_at = utcnow()


def revoke_all_sessions(db: Session, user_id: str, *, except_id: str | None = None) -> None:
    stmt = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if except_id:
        stmt = stmt.where(AuthSession.id != except_id)
    db.execute(stmt.values(revoked_at=utcnow()))


def set_session_cookies(response: Response, token: str, csrf: str) -> None:
    settings = get_settings()
    max_age = settings.session_absolute_days * 24 * 3600
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf,
        max_age=max_age,
        httponly=False,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")


def create_password_reset(db: Session, user: User) -> str:
    token = new_opaque_token(40)
    now = utcnow()
    db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now + timedelta(hours=1),
        )
    )
    return token


def consume_password_reset(db: Session, token: str, new_password: str) -> User:
    problems = validate_password_strength(new_password)
    if problems:
        raise bad_request(problems[0], {"password": problems})
    record = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
    )
    now = utcnow()
    if not record or record.used_at is not None or record.expires_at <= now:
        raise bad_request("This password reset link is invalid or has expired")
    user = db.get(User, record.user_id)
    if not user:
        raise bad_request("This password reset link is invalid or has expired")
    user.password_hash = hash_password(new_password)
    record.used_at = now
    revoke_all_sessions(db, user.id)
    return user


def create_invitation(
    db: Session, *, workspace: Workspace, email: str, role: str, invited_by: User
) -> tuple[Invitation, str]:
    email = normalize_email(email)
    validate_email_shape(email)
    if find_user_by_email(db, email):
        existing = db.scalar(
            select(WorkspaceMember)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(WorkspaceMember.workspace_id == workspace.id, User.email == email)
        )
        if existing:
            raise ApiError(409, "already_member", "This person is already a workspace member")
    token = new_opaque_token(40)
    invitation = Invitation(
        workspace_id=workspace.id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        invited_by_id=invited_by.id,
        expires_at=utcnow() + timedelta(days=7),
    )
    db.add(invitation)
    db.flush()
    return invitation, token


def accept_invitation(
    db: Session,
    token: str,
    *,
    current_user: User | None,
    name: str = "",
    password: str | None = None,
) -> tuple[Workspace, User]:
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    now = utcnow()
    if not invitation or invitation.accepted_at is not None or invitation.expires_at <= now:
        raise bad_request("This invitation is invalid or has expired")
    user = current_user
    if user is None:
        user = find_user_by_email(db, invitation.email)
        if user is None:
            if not password:
                raise bad_request(
                    "An account is required. Provide a name and password to create one."
                )
            user = create_user(
                db, email=invitation.email, password=password, name=name or invitation.email
            )
        elif password:
            # Existing account holders must authenticate; do not allow token-only takeover.
            raise bad_request("Sign in first to accept this invitation")
    if normalize_email(user.email) != invitation.email:
        raise unauthorized("This invitation was issued to a different email address")
    existing = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == invitation.workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if not existing:
        db.add(
            WorkspaceMember(
                workspace_id=invitation.workspace_id, user_id=user.id, role=invitation.role
            )
        )
    invitation.accepted_at = now
    from repozen.services.email_outbox import cancel_pending_email

    cancel_pending_email(db, purpose="invitation", related_id=invitation.id)
    workspace = db.get(Workspace, invitation.workspace_id)
    if not workspace:
        raise bad_request("This invitation is invalid or has expired")
    return workspace, user


def change_password(db: Session, user: User, current_password: str, new_password: str) -> None:
    if not verify_password(current_password, user.password_hash):
        raise bad_request("Current password is incorrect")
    problems = validate_password_strength(new_password)
    if problems:
        raise bad_request(problems[0], {"password": problems})
    user.password_hash = hash_password(new_password)
    revoke_all_sessions(db, user.id)


def sanitize_user_agent(agent: str | None) -> str | None:
    return redact_text(agent, max_length=255) if agent else None


def generate_webhook_secret() -> str:
    return secrets.token_hex(32)
