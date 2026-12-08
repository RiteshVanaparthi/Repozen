"""Workspace lifecycle services."""

from __future__ import annotations

import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.constants import Role
from repozen.models import User, Workspace, WorkspaceMember

DEFAULT_WORKSPACE_SETTINGS: dict[str, object] = {
    "scanners": {"dependency": True, "secrets": True, "sast": True},
    "notify_severity": "high",
    "retention_days": 90,
    "allow_external_ai": False,
    "demo": False,
}


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:100] or "workspace"


def unique_slug(db: Session, base: str) -> str:
    slug = slugify(base)
    candidate = slug
    for _ in range(20):
        exists = db.scalar(select(Workspace.id).where(Workspace.slug == candidate))
        if not exists:
            return candidate
        candidate = f"{slug}-{secrets.token_hex(3)}"
    return f"{slug}-{secrets.token_hex(6)}"


def create_workspace(
    db: Session, *, name: str, owner: User, description: str = ""
) -> Workspace:
    workspace = Workspace(
        name=name.strip()[:120] or f"{owner.name or 'Personal'} workspace",
        slug=unique_slug(db, name or owner.email.split("@")[0]),
        description=description.strip()[:1000],
        created_by_id=owner.id,
        settings=dict(DEFAULT_WORKSPACE_SETTINGS),
    )
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=owner.id, role=Role.OWNER.value))
    db.flush()
    return workspace


def personal_workspace_name(user: User) -> str:
    first = (user.name or user.email.split("@")[0]).strip().split()[0]
    return f"{first}'s workspace" if first else "Personal workspace"
