"""Workspace-scoped authorisation helpers.

Every tenant-owned lookup goes through these helpers so that a missing
membership yields a 404/403 instead of exposing another workspace's data.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.constants import ROLE_RANK, Role
from repozen.errors import ApiError, forbidden, not_found
from repozen.models import Repository, User, Workspace, WorkspaceMember


@dataclass
class WorkspaceAccess:
    workspace: Workspace
    membership: WorkspaceMember
    role: str

    @property
    def can_write(self) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[Role.DEVELOPER]

    @property
    def can_manage(self) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[Role.ADMIN]

    @property
    def is_owner(self) -> bool:
        return self.role == Role.OWNER


def require_workspace(
    db: Session,
    user: User,
    workspace_id: str,
    min_role: Role = Role.VIEWER,
) -> WorkspaceAccess:
    membership = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    workspace = db.get(Workspace, workspace_id)
    if not membership or not workspace:
        raise not_found("Workspace")
    if ROLE_RANK.get(membership.role, 0) < ROLE_RANK[min_role]:
        raise forbidden(
            f"This action requires the {min_role.value} role or higher in this workspace"
        )
    return WorkspaceAccess(workspace=workspace, membership=membership, role=membership.role)


def require_repository(
    db: Session,
    user: User,
    repository_id: str,
    min_role: Role = Role.VIEWER,
) -> tuple[Repository, WorkspaceAccess]:
    repo = db.get(Repository, repository_id)
    if not repo:
        raise not_found("Repository")
    try:
        access = require_workspace(db, user, repo.workspace_id, min_role)
    except ApiError as exc:
        if exc.status_code == 403:
            raise
        # Do not reveal that a repository exists in another workspace.
        raise not_found("Repository") from None
    return repo, access


def get_user_workspaces(db: Session, user: User) -> list[tuple[Workspace, str]]:
    rows = db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]
