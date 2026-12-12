"""In-app notification creation."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.config import get_settings
from repozen.constants import SEVERITY_RANK
from repozen.logging_setup import get_logger
from repozen.models import Notification, User, Workspace, WorkspaceMember
from repozen.services.email import EmailDeliveryError
from repozen.services.email_outbox import queue_transactional_email

logger = get_logger("repozen.notifications")


def notify_workspace(
    db: Session,
    *,
    workspace_id: str,
    notification_type: str,
    title: str,
    body: str,
    level: str = "info",
    link: str | None = None,
    dedupe_key: str | None = None,
    exclude_user_id: str | None = None,
) -> int:
    workspace = db.get(Workspace, workspace_id)
    if not workspace:
        return 0
    threshold = str((workspace.settings or {}).get("notify_severity") or "high").lower()
    severity_types = {"new_findings", "critical_finding"}
    severity_gate = notification_type in severity_types and level in SEVERITY_RANK
    if severity_gate and SEVERITY_RANK[level] < SEVERITY_RANK.get(threshold, 4):
        return 0
    db.flush()
    members = db.execute(
        select(WorkspaceMember.user_id, User.preferences, User.email)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
    ).all()
    settings = get_settings()
    created = 0
    for user_id, preferences, email in members:
        if exclude_user_id and user_id == exclude_user_id:
            continue
        pref = (preferences or {}).get("notify_severity")
        pref_gate = pref and notification_type == "new_findings" and level in SEVERITY_RANK
        if pref_gate and SEVERITY_RANK[level] < SEVERITY_RANK.get(str(pref), 1):
            continue
        key = f"{dedupe_key}:{user_id}" if dedupe_key else None
        if key:
            exists = db.scalar(select(Notification.id).where(Notification.dedupe_key == key))
            if exists:
                continue
        notification = Notification(
            workspace_id=workspace_id,
            user_id=user_id,
            type=notification_type,
            title=title[:300],
            body=body[:2000],
            level=level,
            link=link,
            dedupe_key=key,
        )
        db.add(notification)
        created += 1
        if settings.email_configured and (preferences or {}).get("email_enabled") is True:
            safe_link = "/notifications"
            if link and link.startswith("/") and not link.startswith("//"):
                safe_link = link
            email_body = (
                f"{body[:2000]}\n\n"
                f"Open Repozen: {settings.public_web_url.rstrip('/')}{safe_link}"
            )
            try:
                db.flush()
                queue_transactional_email(
                    db,
                    to=email,
                    subject=f"[Repozen] {' '.join(title.splitlines())}"[:300],
                    body=email_body,
                    purpose="notification",
                    workspace_id=workspace_id,
                    related_id=notification.id,
                    dedupe_key=f"notification:{key}" if key else None,
                )
            except EmailDeliveryError:
                logger.warning(
                    "Could not queue a notification email for workspace %s", workspace_id
                )
    return created
