"""In-app notification creation."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.constants import SEVERITY_RANK
from repozen.models import Notification, User, Workspace, WorkspaceMember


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
    members = db.execute(
        select(WorkspaceMember.user_id, User.preferences)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
    ).all()
    created = 0
    for user_id, preferences in members:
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
        db.add(
            Notification(
                workspace_id=workspace_id,
                user_id=user_id,
                type=notification_type,
                title=title[:300],
                body=body[:2000],
                level=level,
                link=link,
                dedupe_key=key,
            )
        )
        created += 1
    return created
