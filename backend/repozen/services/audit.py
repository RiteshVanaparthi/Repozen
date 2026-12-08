"""Audit logging helpers."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from repozen.models import AuditLog, User


def _clean_metadata(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return "…"
    if isinstance(value, dict):
        return {
            str(k): _clean_metadata(v, depth + 1)
            for k, v in list(value.items())[:50]
            if str(k).lower() not in {"password", "token", "secret", "api_key", "authorization"}
        }
    if isinstance(value, list):
        return [_clean_metadata(v, depth + 1) for v in value[:50]]
    if isinstance(value, str):
        return value[:500]
    return value


def record_audit(
    db: Session,
    *,
    workspace_id: str | None,
    actor: User | None,
    action: str,
    target_type: str = "",
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
    actor_label: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        workspace_id=workspace_id,
        actor_id=actor.id if actor else None,
        actor_label=actor_label or (actor.email if actor else "system"),
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata_json=_clean_metadata(metadata or {}),
        ip_address=ip_address,
    )
    db.add(entry)
    return entry
