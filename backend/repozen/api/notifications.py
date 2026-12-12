"""In-app notification routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, get_auth_context
from repozen.config import get_settings
from repozen.db import get_db, utcnow
from repozen.errors import not_found
from repozen.models import Notification, Workspace
from repozen.schemas import NotificationSettings
from repozen.serializers import notification_dict
from repozen.services.access import require_workspace

router = APIRouter(tags=["notifications"])


@router.get("/notifications")
def list_notifications(
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(Notification).where(Notification.user_id == context.user.id)
    count_stmt = select(func.count()).select_from(Notification).where(
        Notification.user_id == context.user.id
    )
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
        count_stmt = count_stmt.where(Notification.read_at.is_(None))
    total = db.scalar(count_stmt) or 0
    notifications = db.scalars(
        stmt.order_by(Notification.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    unread = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == context.user.id, Notification.read_at.is_(None))
    ) or 0
    workspace_names = {
        workspace.id: workspace.name
        for workspace in db.scalars(
            select(Workspace).where(
                Workspace.id.in_({item.workspace_id for item in notifications})
            )
        ).all()
    }
    return {
        "items": [
            {
                **notification_dict(notification),
                "workspace_name": workspace_names.get(notification.workspace_id, ""),
            }
            for notification in notifications
        ],
        "total": total,
        "unread": unread,
        "page": page,
        "page_size": page_size,
    }


@router.get("/workspaces/{workspace_id}/notifications")
def list_workspace_notifications(
    workspace_id: str,
    unread_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    stmt = select(Notification).where(
        Notification.user_id == context.user.id,
        Notification.workspace_id == workspace_id,
    )
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    notifications = db.scalars(
        stmt.order_by(Notification.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [notification_dict(notification) for notification in notifications],
        "unread": db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == context.user.id,
                Notification.workspace_id == workspace_id,
                Notification.read_at.is_(None),
            )
        ) or 0,
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    notification = db.get(Notification, notification_id)
    if not notification or notification.user_id != context.user.id:
        raise not_found("Notification")
    if notification.read_at is None:
        notification.read_at = utcnow()
        db.commit()
    return notification_dict(notification)


@router.post("/notifications/read-all")
def mark_all_read(
    workspace_id: str | None = None,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(Notification).where(
        Notification.user_id == context.user.id, Notification.read_at.is_(None)
    )
    if workspace_id:
        require_workspace(db, context.user, workspace_id)
        stmt = stmt.where(Notification.workspace_id == workspace_id)
    notifications = db.scalars(stmt.limit(1000)).all()
    for notification in notifications:
        notification.read_at = utcnow()
    db.commit()
    return {"updated": len(notifications)}


@router.delete("/notifications/{notification_id}")
def delete_notification(
    notification_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    notification = db.get(Notification, notification_id)
    if not notification or notification.user_id != context.user.id:
        raise not_found("Notification")
    db.delete(notification)
    db.commit()
    return {"ok": True}


@router.get("/notifications/settings")
def get_notification_settings(
    context: AuthContext = Depends(get_auth_context),
) -> dict:
    preferences = context.user.preferences or {}
    return {
        "notify_severity": preferences.get("notify_severity", "high"),
        "email_enabled": bool(preferences.get("email_enabled", False)),
        "email_configured": get_settings().email_configured,
    }


@router.put("/notifications/settings")
def update_notification_settings(
    payload: NotificationSettings,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    preferences = dict(context.user.preferences or {})
    preferences["notify_severity"] = payload.notify_severity
    preferences["email_enabled"] = payload.email_enabled
    context.user.preferences = preferences
    db.commit()
    return {
        "notify_severity": preferences["notify_severity"],
        "email_enabled": preferences["email_enabled"],
        "email_configured": get_settings().email_configured,
    }
