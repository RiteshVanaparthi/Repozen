"""Workspace, member, invitation and audit API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, enforce_rate_limit, get_auth_context
from repozen.config import get_settings
from repozen.constants import Role
from repozen.db import get_db, utcnow
from repozen.errors import bad_request, forbidden, not_found
from repozen.logging_setup import get_logger
from repozen.models import (
    AuditLog,
    EmailOutbox,
    Finding,
    Invitation,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from repozen.schemas import (
    InvitationAccept,
    InvitationOut,
    InviteCreate,
    MemberOut,
    MemberUpdate,
    WorkspaceCreate,
    WorkspaceSettingsUpdate,
    WorkspaceUpdate,
)
from repozen.security import hash_token
from repozen.serializers import (
    audit_dict,
    invitation_dict,
    member_dict,
    workspace_dict,
)
from repozen.services.access import get_user_workspaces, require_workspace
from repozen.services.audit import record_audit
from repozen.services.auth import (
    accept_invitation,
    create_invitation,
)
from repozen.services.email_outbox import cancel_pending_email, queue_transactional_email
from repozen.services.workspaces import create_workspace
from repozen.storage import remove_repository_data

router = APIRouter(tags=["workspaces"])
logger = get_logger("repozen.api.workspaces")


# ---------------------------------------------------------------------------
# Workspace CRUD
# ---------------------------------------------------------------------------


@router.get("/workspaces")
def list_workspaces(
    context: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)
) -> dict:
    items = []
    for workspace, role in get_user_workspaces(db, context.user):
        repo_count = db.scalar(
            select(func.count()).select_from(Repository).where(
                Repository.workspace_id == workspace.id
            )
        )
        open_findings = db.scalar(
            select(func.count()).select_from(Finding).where(
                Finding.workspace_id == workspace.id,
                Finding.status.in_(["open", "in_review", "reopened"]),
            )
        )
        data = workspace_dict(workspace, role)
        data["repository_count"] = repo_count or 0
        data["open_findings"] = open_findings or 0
        items.append(data)
    return {"items": items}


@router.post("/workspaces", status_code=status.HTTP_201_CREATED)
def create_new_workspace(
    payload: WorkspaceCreate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(request, "workspace-create", limit=10, window=3600)
    workspace = create_workspace(
        db, name=payload.name, owner=context.user, description=payload.description
    )
    record_audit(
        db,
        workspace_id=workspace.id,
        actor=context.user,
        action="workspace.created",
        target_type="workspace",
        target_id=workspace.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return workspace_dict(workspace, Role.OWNER.value)


@router.get("/workspaces/{workspace_id}")
def get_workspace(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id)
    data = workspace_dict(access.workspace, access.role)
    data["repository_count"] = db.scalar(
        select(func.count()).select_from(Repository).where(
            Repository.workspace_id == workspace_id
        )
    )
    return data


@router.patch("/workspaces/{workspace_id}")
def update_workspace(
    workspace_id: str,
    payload: WorkspaceUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.ADMIN)
    workspace = access.workspace
    if payload.name is not None:
        workspace.name = payload.name.strip()
    if payload.description is not None:
        workspace.description = payload.description.strip()
    record_audit(
        db,
        workspace_id=workspace.id,
        actor=context.user,
        action="workspace.updated",
        target_type="workspace",
        target_id=workspace.id,
        metadata={"fields": [k for k, v in payload.model_dump().items() if v is not None]},
        ip_address=client_ip(request),
    )
    db.commit()
    return workspace_dict(workspace, access.role)


@router.patch("/workspaces/{workspace_id}/settings")
def update_workspace_settings(
    workspace_id: str,
    payload: WorkspaceSettingsUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.ADMIN)
    workspace = access.workspace
    settings = dict(workspace.settings or {})
    if payload.scanners is not None:
        allowed = {"dependency", "secret", "sast"}
        scanners = dict(settings.get("scanners") or {})
        for key, value in payload.scanners.items():
            if key in allowed:
                scanners[key] = bool(value)
        settings["scanners"] = scanners
    if payload.notify_severity is not None:
        settings["notify_severity"] = payload.notify_severity
    if payload.retention_days is not None:
        settings["retention_days"] = payload.retention_days
    if payload.allow_external_ai is not None:
        settings["allow_external_ai"] = payload.allow_external_ai
    if payload.security_policy is not None:
        policy = dict(settings.get("security_policy") or {})
        for key, value in payload.security_policy.model_dump(exclude_unset=True).items():
            if value is None:
                policy.pop(key, None)
            else:
                policy[key] = value
        settings["security_policy"] = policy
    workspace.settings = settings
    record_audit(
        db,
        workspace_id=workspace.id,
        actor=context.user,
        action="workspace.settings_updated",
        target_type="workspace",
        target_id=workspace.id,
        metadata={"fields": list(payload.model_dump(exclude_none=True).keys())},
        ip_address=client_ip(request),
    )
    db.commit()
    return workspace_dict(workspace, access.role)


@router.delete("/workspaces/{workspace_id}")
def delete_workspace(
    workspace_id: str,
    request: Request,
    confirm: str = Query(..., description="Workspace slug to confirm deletion"),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.OWNER)
    workspace = access.workspace
    if confirm != workspace.slug:
        raise bad_request("Confirmation slug does not match the workspace")
    repo_ids = list(
        db.scalars(select(Repository.id).where(Repository.workspace_id == workspace.id)).all()
    )
    record_audit(
        db,
        workspace_id=None,
        actor=context.user,
        action="workspace.deleted",
        target_type="workspace",
        target_id=workspace.id,
        metadata={"name": workspace.name},
        ip_address=client_ip(request),
    )
    db.delete(workspace)
    db.commit()
    for repo_id in repo_ids:
        remove_repository_data(repo_id)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Members
# ---------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/members", response_model=list[MemberOut])
def list_members(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[dict]:
    require_workspace(db, context.user, workspace_id)
    rows = db.execute(
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at.asc())
    ).all()
    return [member_dict(member, user) for member, user in rows]


def _owner_count(db: Session, workspace_id: str) -> int:
    return db.scalar(
        select(func.count()).select_from(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.role == Role.OWNER.value,
        )
    ) or 0


@router.patch("/workspaces/{workspace_id}/members/{member_id}")
def update_member(
    workspace_id: str,
    member_id: str,
    payload: MemberUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.ADMIN)
    member = db.get(WorkspaceMember, member_id)
    if not member or member.workspace_id != workspace_id:
        raise not_found("Member")
    if member.role == Role.OWNER.value and not access.is_owner:
        raise forbidden("Only an owner can change another owner's role")
    if payload.role == Role.OWNER and not access.is_owner:
        raise forbidden("Only an owner can grant the owner role")
    if member.role == Role.OWNER.value and payload.role != Role.OWNER and _owner_count(
        db, workspace_id
    ) <= 1:
        raise bad_request("A workspace must have at least one owner")
    role_value = payload.role.value if isinstance(payload.role, Role) else str(payload.role)
    member.role = role_value
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="member.role_changed",
        target_type="member",
        target_id=member.id,
        metadata={"user_id": member.user_id, "role": role_value},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"ok": True, "id": member.id, "role": member.role}


@router.delete("/workspaces/{workspace_id}/members/{member_id}")
def remove_member(
    workspace_id: str,
    member_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.VIEWER)
    member = db.get(WorkspaceMember, member_id)
    if not member or member.workspace_id != workspace_id:
        raise not_found("Member")
    is_self = member.user_id == context.user.id
    if not is_self and not access.can_manage:
        raise forbidden("This action requires the admin role or higher")
    if member.role == Role.OWNER.value:
        if not access.is_owner:
            raise forbidden("Only an owner can remove an owner")
        if _owner_count(db, workspace_id) <= 1:
            raise bad_request("A workspace must have at least one owner")
    if member.role == Role.OWNER.value and not is_self:
        raise forbidden("Transfer ownership before removing an owner")
    db.delete(member)
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="member.removed",
        target_type="member",
        target_id=member.id,
        metadata={"user_id": member.user_id, "self": is_self},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/invitations", response_model=list[InvitationOut])
def list_invitations(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[dict]:
    require_workspace(db, context.user, workspace_id, Role.ADMIN)
    invitations = db.scalars(
        select(Invitation)
        .where(Invitation.workspace_id == workspace_id)
        .order_by(Invitation.created_at.desc())
    ).all()
    delivery_by_invitation: dict[str, str] = {}
    invitation_ids = [inv.id for inv in invitations]
    if invitation_ids:
        deliveries = db.scalars(
            select(EmailOutbox)
            .where(
                EmailOutbox.purpose == "invitation",
                EmailOutbox.related_id.in_(invitation_ids),
            )
            .order_by(EmailOutbox.created_at.desc())
        ).all()
        for delivery in deliveries:
            if delivery.related_id and delivery.related_id not in delivery_by_invitation:
                if delivery.status == "sent":
                    delivery_by_invitation[delivery.related_id] = "sent"
                elif delivery.status == "dead":
                    delivery_by_invitation[delivery.related_id] = "failed"
                elif delivery.status == "cancelled":
                    delivery_by_invitation[delivery.related_id] = "cancelled"
                else:
                    delivery_by_invitation[delivery.related_id] = "queued"
    return [
        invitation_dict(inv, email_delivery=delivery_by_invitation.get(inv.id, "not_configured"))
        for inv in invitations
    ]


@router.post(
    "/workspaces/{workspace_id}/invitations",
    response_model=InvitationOut,
    response_model_exclude_unset=True,
    status_code=status.HTTP_201_CREATED,
)
def invite_member(
    workspace_id: str,
    payload: InviteCreate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.ADMIN)
    invitation, token = create_invitation(
        db,
        workspace=access.workspace,
        email=str(payload.email),
        role=payload.role,
        invited_by=context.user,
    )
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="invitation.created",
        target_type="invitation",
        target_id=invitation.id,
        metadata={"email": invitation.email, "role": invitation.role},
        ip_address=client_ip(request),
    )
    invite_url = None
    settings = get_settings()
    delivery_status = "not_configured"
    if settings.email_configured:
        base_url = settings.public_web_url.rstrip("/")
        mail_invite_url = f"{base_url}/accept-invite?token={token}"
        role_label = invitation.role.value if isinstance(invitation.role, Role) else invitation.role
        queue_transactional_email(
            db,
            to=invitation.email,
            subject=f"Invitation to join {access.workspace.name} on Repozen",
            body=(
                f"An invitation was created to join {access.workspace.name} "
                f"on Repozen as a {role_label}.\n\n"
                f"Accept the invitation within seven days:\n{mail_invite_url}\n\n"
                "If this invitation was unexpected, this message can be ignored."
            ),
            purpose="invitation",
            workspace_id=workspace_id,
            related_id=invitation.id,
        )
        delivery_status = "queued"
    elif settings.expose_tokens:
        base_url = settings.public_web_url.rstrip("/")
        invite_url = f"{base_url}/accept-invite?token={token}"
    response = invitation_dict(invitation, invite_url, delivery_status)
    db.commit()
    return response


@router.delete("/workspaces/{workspace_id}/invitations/{invitation_id}")
def revoke_invitation(
    workspace_id: str,
    invitation_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id, Role.ADMIN)
    invitation = db.get(Invitation, invitation_id)
    if not invitation or invitation.workspace_id != workspace_id:
        raise not_found("Invitation")
    cancel_pending_email(db, purpose="invitation", related_id=invitation.id)
    db.delete(invitation)
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="invitation.revoked",
        target_type="invitation",
        target_id=invitation_id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {"ok": True}


public_router = APIRouter(tags=["invitations"])


@public_router.get("/invitations/preview")
def preview_invitation(
    token: str = Query(..., min_length=20, max_length=200),
    db: Session = Depends(get_db),
) -> dict:
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if not invitation or invitation.accepted_at or invitation.expires_at <= utcnow():
        raise bad_request("This invitation is invalid or has expired")
    workspace = db.get(Workspace, invitation.workspace_id)
    return {
        "workspace_name": workspace.name if workspace else "",
        "email": invitation.email,
        "role": invitation.role,
    }


@public_router.post("/invitations/accept")
def accept_invite(
    payload: InvitationAccept,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(request, "invite-accept", limit=10, window=3600)
    # Resolve an optional existing session without forcing authentication.
    context_user = None
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        from repozen.services.auth import get_session

        result = get_session(db, token)
        if result:
            context_user = result[1]
    workspace, user = accept_invitation(
        db,
        payload.token,
        current_user=context_user,
        name=payload.name,
        password=payload.password,
    )
    record_audit(
        db,
        workspace_id=workspace.id,
        actor=user,
        action="invitation.accepted",
        target_type="workspace",
        target_id=workspace.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {
        "ok": True,
        "workspace": workspace_dict(workspace),
        "user": {"id": user.id, "email": user.email},
    }


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/audit-logs")
def list_audit_logs(
    workspace_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    action: str | None = None,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id, Role.ADMIN)
    stmt = select(AuditLog).where(AuditLog.workspace_id == workspace_id)
    count_stmt = select(func.count()).select_from(AuditLog).where(
        AuditLog.workspace_id == workspace_id
    )
    if action:
        escaped = action[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        stmt = stmt.where(AuditLog.action.ilike(pattern, escape="\\"))
        count_stmt = count_stmt.where(AuditLog.action.ilike(pattern, escape="\\"))
    total = db.scalar(count_stmt) or 0
    entries = db.scalars(
        stmt.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [audit_dict(entry) for entry in entries],
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_next": page * page_size < total,
    }
