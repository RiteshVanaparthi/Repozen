"""Authentication API routes."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.api.deps import (
    AuthContext,
    client_ip,
    enforce_login_rate_limit,
    enforce_rate_limit,
    get_auth_context,
)
from repozen.config import get_settings
from repozen.db import get_db
from repozen.errors import ApiError, bad_request, unauthorized
from repozen.logging_setup import get_logger
from repozen.models import AuthSession, User
from repozen.schemas import (
    LoginRequest,
    MeResponse,
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    ProfileUpdate,
    RegisterRequest,
)
from repozen.serializers import iso, user_dict
from repozen.services.access import get_user_workspaces
from repozen.services.audit import record_audit
from repozen.services.auth import (
    authenticate,
    change_password,
    clear_session_cookies,
    consume_password_reset,
    create_password_reset,
    create_session,
    create_user,
    find_user_by_email,
    revoke_all_sessions,
    revoke_session,
    set_session_cookies,
)
from repozen.services.email import EmailDeliveryError, send_transactional_email
from repozen.services.workspaces import create_workspace

router = APIRouter(prefix="/auth", tags=["auth"])
logger = get_logger("repozen.api.auth")


def _send_reset_email(to: str, display_name: str, reset_url: str) -> None:
    try:
        send_transactional_email(
            to=to,
            subject="Reset your Repozen password",
            body=(
                f"Hello {display_name},\n\n"
                "Use this link within one hour to reset your Repozen password:\n"
                f"{reset_url}\n\n"
                "If you did not request this reset, you can ignore this message."
            ),
        )
    except EmailDeliveryError:
        logger.warning("Password reset email delivery failed")


def _me_payload(db: Session, user: User, csrf: str) -> dict:
    workspaces = [
        {"id": ws.id, "name": ws.name, "slug": ws.slug, "role": role}
        for ws, role in get_user_workspaces(db, user)
    ]
    return {"user": user_dict(user), "workspaces": workspaces, "csrf_token": csrf}


@router.post("/register", response_model=MeResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(request, "register", limit=5, window=3600)
    user = create_user(db, email=str(payload.email), password=payload.password, name=payload.name)
    workspace = create_workspace(
        db,
        name=payload.workspace_name or f"{payload.name.strip() or 'My'} workspace",
        owner=user,
    )
    _session, token, csrf = create_session(db, user, request)
    record_audit(
        db,
        workspace_id=workspace.id,
        actor=user,
        action="auth.register",
        target_type="workspace",
        target_id=workspace.id,
        ip_address=client_ip(request),
    )
    db.commit()
    set_session_cookies(response, token, csrf)
    return _me_payload(db, user, csrf)


@router.post("/login", response_model=MeResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    email = str(payload.email)
    enforce_login_rate_limit(request, email)
    user = authenticate(db, email, payload.password)
    if not user:
        record_audit(
            db,
            workspace_id=None,
            actor=None,
            actor_label=email[:120],
            action="auth.login_failed",
            ip_address=client_ip(request),
        )
        db.commit()
        raise unauthorized("Invalid email or password")
    session, token, csrf = create_session(db, user, request)
    record_audit(
        db,
        workspace_id=None,
        actor=user,
        action="auth.login",
        target_type="auth_session",
        target_id=session.id,
        ip_address=client_ip(request),
    )
    db.commit()
    set_session_cookies(response, token, csrf)
    return _me_payload(db, user, csrf)


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    revoke_session(db, context.session)
    record_audit(
        db,
        workspace_id=None,
        actor=context.user,
        action="auth.logout",
        ip_address=client_ip(request),
    )
    db.commit()
    clear_session_cookies(response)
    return {"ok": True}


@router.get("/me", response_model=MeResponse)
def me(
    response: Response,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    response.set_cookie(
        settings.csrf_cookie_name,
        context.session.csrf_token,
        max_age=settings.session_absolute_days * 24 * 3600,
        httponly=False,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )
    return _me_payload(db, context.user, context.session.csrf_token)


@router.get("/sessions")
def list_sessions(
    context: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)
) -> dict:
    sessions = db.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == context.user.id, AuthSession.revoked_at.is_(None))
        .order_by(AuthSession.created_at.desc())
    ).all()
    return {
        "items": [
            {
                "id": s.id,
                "created_at": iso(s.created_at),
                "last_used_at": iso(s.last_used_at),
                "expires_at": iso(s.expires_at),
                "ip_address": s.ip_address,
                "user_agent": s.user_agent,
                "current": s.id == context.session.id,
            }
            for s in sessions
        ]
    }


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    session = db.get(AuthSession, session_id)
    if not session or session.user_id != context.user.id:
        raise ApiError(404, "not_found", "Session not found")
    revoke_session(db, session)
    db.commit()
    return {"ok": True}


@router.post("/sessions/revoke-others")
def revoke_other_sessions(
    context: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)
) -> dict:
    revoke_all_sessions(db, context.user.id, except_id=context.session.id)
    db.commit()
    return {"ok": True}


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(request, "password-reset", limit=5, window=3600)
    user = find_user_by_email(db, str(payload.email))
    response: dict = {
        "ok": True,
        "message": "If an account exists for that email, a reset link has been created.",
    }
    if user:
        token = create_password_reset(db, user)
        record_audit(
            db,
            workspace_id=None,
            actor=None,
            actor_label=user.email,
            action="auth.password_reset_requested",
            target_type="user",
            target_id=user.id,
            ip_address=client_ip(request),
        )
        db.commit()
        settings = get_settings()
        if settings.email_configured:
            reset_url = f"{settings.public_web_url}/reset-password?token={token}"
            background_tasks.add_task(
                _send_reset_email, user.email, user.name or user.email, reset_url
            )
        elif settings.expose_tokens:
            response["reset_token"] = token
            response["reset_url"] = f"{settings.public_web_url}/reset-password?token={token}"
            response["dev_note"] = (
                "Email delivery is not configured. This token is exposed because "
                "REPOZEN_ENVIRONMENT is not production."
            )
    else:
        db.commit()
    return response


@router.post("/password-reset/confirm")
def confirm_password_reset(
    payload: PasswordResetConfirm, db: Session = Depends(get_db)
) -> dict:
    consume_password_reset(db, payload.token, payload.password)
    db.commit()
    return {"ok": True, "message": "Password updated. Sign in with your new password."}


@router.post("/change-password")
def change_current_password(
    payload: PasswordChange,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    change_password(db, context.user, payload.current_password, payload.new_password)
    record_audit(
        db,
        workspace_id=None,
        actor=context.user,
        action="auth.password_changed",
        ip_address=client_ip(request),
    )
    db.commit()
    return {"ok": True, "message": "Password changed. Other sessions were signed out."}


@router.patch("/profile")
def update_profile(
    payload: ProfileUpdate,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    if payload.name is not None:
        cleaned = payload.name.strip()
        if not cleaned:
            raise bad_request("Name cannot be empty")
        context.user.name = cleaned[:120]
    if payload.preferences is not None:
        current = dict(context.user.preferences or {})
        current["notify_severity"] = payload.preferences.notify_severity
        current["email_notifications"] = payload.preferences.email_enabled
        context.user.preferences = current
    db.commit()
    return {"ok": True, "user": user_dict(context.user)}
