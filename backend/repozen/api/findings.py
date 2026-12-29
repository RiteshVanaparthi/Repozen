"""Finding triage, collaboration, suppression and statistics routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, get_auth_context
from repozen.constants import (
    CATEGORIES,
    FINDING_STATUSES,
    SEVERITIES,
    FindingStatus,
    Role,
)
from repozen.db import as_utc, get_db, utcnow
from repozen.errors import bad_request, not_found
from repozen.jobs.queue import enqueue_job
from repozen.models import (
    Finding,
    FindingComment,
    FindingOccurrence,
    FindingStateHistory,
    RemediationVerification,
    Repository,
    Scan,
    Suppression,
    User,
    WorkspaceMember,
)
from repozen.scanners.normalizer import apply_manual_status
from repozen.schemas import (
    CommentCreate,
    FindingBulkUpdate,
    FindingUpdate,
    RemediationVerificationCreate,
    SuppressionCreate,
)
from repozen.serializers import (
    comment_dict,
    finding_detail,
    finding_summary,
    iso,
    state_history_dict,
    user_dict,
)
from repozen.services.access import require_repository, require_workspace
from repozen.services.audit import record_audit

router = APIRouter(tags=["findings"])

ACTIVE_STATUSES = ["open", "in_review", "reopened"]


def _require_finding(db: Session, user, finding_id: str) -> tuple[Finding, Repository]:
    finding = db.get(Finding, finding_id)
    if not finding:
        raise not_found("Finding")
    repository = db.get(Repository, finding.repository_id)
    if not repository:
        raise not_found("Finding")
    require_repository(db, user, repository.id)
    return finding, repository


def _finding_filters(
    stmt,
    *,
    workspace_id: str | None = None,
    repository_id: str | None = None,
    severity: list[str] | None = None,
    status: list[str] | None = None,
    category: list[str] | None = None,
    scanner: list[str] | None = None,
    q: str = "",
    assignee_id: str | None = None,
    active_only: bool = False,
):
    if workspace_id:
        stmt = stmt.where(Finding.workspace_id == workspace_id)
    if repository_id:
        stmt = stmt.where(Finding.repository_id == repository_id)
    if severity:
        stmt = stmt.where(Finding.severity.in_([s for s in severity if s in SEVERITIES]))
    if status:
        stmt = stmt.where(Finding.status.in_([s for s in status if s in FINDING_STATUSES]))
    elif active_only:
        stmt = stmt.where(Finding.status.in_(ACTIVE_STATUSES))
    if category:
        stmt = stmt.where(Finding.category.in_([c for c in category if c in CATEGORIES]))
    if scanner:
        stmt = stmt.where(Finding.scanner.in_(scanner[:10]))
    if assignee_id:
        if assignee_id == "unassigned":
            stmt = stmt.where(Finding.assignee_id.is_(None))
        else:
            stmt = stmt.where(Finding.assignee_id == assignee_id)
    if q:
        escaped = q[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        term = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                Finding.title.ilike(term, escape="\\"),
                Finding.rule_id.ilike(term, escape="\\"),
                Finding.package_name.ilike(term, escape="\\"),
                Finding.manifest_path.ilike(term, escape="\\"),
            )
        )
    return stmt


@router.get("/workspaces/{workspace_id}/findings")
def list_workspace_findings(
    workspace_id: str,
    severity: list[str] = Query(default=[]),
    status: list[str] = Query(default=[]),
    category: list[str] = Query(default=[]),
    scanner: list[str] = Query(default=[]),
    assignee_id: str | None = None,
    q: str = "",
    active_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    base = _finding_filters(
        select(Finding),
        workspace_id=workspace_id,
        severity=severity,
        status=status,
        category=category,
        scanner=scanner,
        q=q,
        assignee_id=assignee_id,
        active_only=active_only,
    )
    total = db.scalar(
        select(func.count()).select_from(base.subquery())
    ) or 0
    findings = db.scalars(
        base.order_by(Finding.priority_score.desc(), Finding.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    repo_names = {
        repo.id: repo.full_name
        for repo in db.scalars(
            select(Repository).where(
                Repository.id.in_({finding.repository_id for finding in findings})
            )
        ).all()
    }
    return {
        "items": [
            finding_summary(finding, repo_names.get(finding.repository_id, ""))
            for finding in findings
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/repositories/{repository_id}/findings")
def list_repository_findings(
    repository_id: str,
    severity: list[str] = Query(default=[]),
    status: list[str] = Query(default=[]),
    category: list[str] = Query(default=[]),
    scanner: list[str] = Query(default=[]),
    assignee_id: str | None = None,
    q: str = "",
    active_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    base = _finding_filters(
        select(Finding),
        repository_id=repo.id,
        severity=severity,
        status=status,
        category=category,
        scanner=scanner,
        q=q,
        assignee_id=assignee_id,
        active_only=active_only,
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    findings = db.scalars(
        base.order_by(Finding.priority_score.desc(), Finding.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [finding_summary(finding, repo.full_name) for finding in findings],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/workspaces/{workspace_id}/findings/stats")
def finding_stats(
    workspace_id: str,
    repository_id: str | None = None,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    base = select(Finding).where(Finding.workspace_id == workspace_id)
    if repository_id:
        require_repository(db, context.user, repository_id)
        base = base.where(Finding.repository_id == repository_id)
    subquery = base.subquery()

    def group(column):
        return {
            str(key): count
            for key, count in db.execute(
                select(column, func.count()).select_from(subquery).group_by(column)
            ).all()
        }

    severity_counts = group(subquery.c.severity)
    status_counts = group(subquery.c.status)
    category_counts = group(subquery.c.category)
    scanner_counts = group(subquery.c.scanner)
    active = sum(status_counts.get(status, 0) for status in ACTIVE_STATUSES)
    fixable = db.scalar(
        select(func.count()).select_from(subquery).where(
            subquery.c.status.in_(ACTIVE_STATUSES), subquery.c.fix_available.is_(True)
        )
    ) or 0
    repositories = db.execute(
        select(subquery.c.repository_id, func.count())
        .where(subquery.c.status.in_(ACTIVE_STATUSES))
        .group_by(subquery.c.repository_id)
    ).all()
    repository_names = {
        repo.id: repo.full_name
        for repo in db.scalars(
            select(Repository).where(
                Repository.id.in_({row[0] for row in repositories})
            )
        ).all()
    }
    repo_breakdown = [
        {
            "repository_id": repo_id,
            "repository_name": repository_names.get(repo_id, ""),
            "findings": count,
        }
        for repo_id, count in repositories
    ]
    repo_breakdown.sort(key=lambda item: item["findings"], reverse=True)
    return {
        "total": sum(status_counts.values()),
        "active": active,
        "fixable": fixable,
        "by_severity": severity_counts,
        "by_status": status_counts,
        "by_category": category_counts,
        "by_scanner": scanner_counts,
        "by_repository": repo_breakdown[:20],
        "mean_time_to_fix_hours": _mean_time_to_fix(db, workspace_id, repository_id),
    }


def _mean_time_to_fix(
    db: Session, workspace_id: str, repository_id: str | None = None
) -> float | None:
    stmt = select(Finding.created_at, Finding.updated_at).where(
        Finding.workspace_id == workspace_id,
        Finding.status == FindingStatus.FIXED.value,
    )
    if repository_id:
        stmt = stmt.where(Finding.repository_id == repository_id)
    rows = db.execute(stmt.order_by(Finding.updated_at.desc()).limit(500)).all()
    if not rows:
        return None
    durations = [
        (updated - created).total_seconds() / 3600
        for created, updated in rows
        if created and updated and updated >= created
    ]
    return round(sum(durations) / len(durations), 1) if durations else None


@router.get("/findings/{finding_id}")
def get_finding(
    finding_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, repository = _require_finding(db, context.user, finding_id)
    history = db.scalars(
        select(FindingStateHistory)
        .where(FindingStateHistory.finding_id == finding.id)
        .order_by(FindingStateHistory.created_at.desc())
        .limit(50)
    ).all()
    comments = db.scalars(
        select(FindingComment)
        .where(FindingComment.finding_id == finding.id)
        .order_by(FindingComment.created_at.asc())
        .limit(200)
    ).all()
    occurrences = db.scalars(
        select(FindingOccurrence)
        .where(FindingOccurrence.finding_id == finding.id)
        .order_by(FindingOccurrence.created_at.desc())
        .limit(20)
    ).all()
    suppressions = db.scalars(
        select(Suppression)
        .where(Suppression.finding_id == finding.id, Suppression.revoked_at.is_(None))
        .order_by(Suppression.created_at.desc())
    ).all()
    assignee = db.get(User, finding.assignee_id) if finding.assignee_id else None
    return finding_detail(
        finding,
        repository_name=repository.full_name,
        assignee=assignee,
        history=[state_history_dict(entry) for entry in history],
        comments=[comment_dict(comment) for comment in comments],
        occurrences=[
            {
                "id": occurrence.id,
                "scan_id": occurrence.scan_id,
                "commit_sha": occurrence.commit_sha,
                "path": occurrence.path,
                "start_line": occurrence.start_line,
                "end_line": occurrence.end_line,
                "evidence": occurrence.evidence or {},
                "created_at": iso(occurrence.created_at),
            }
            for occurrence in occurrences
        ],
        suppressions=[
            {
                "id": item.id,
                "reason": item.reason,
                "scope": item.scope,
                "created_by_id": item.created_by_id,
                "owner_id": item.owner_id,
                "created_at": iso(item.created_at),
                "expires_at": iso(item.expires_at),
                "revoked_at": iso(item.revoked_at),
            }
            for item in suppressions
        ],
    )


def _validate_assignee(db: Session, workspace_id: str, assignee_id: str | None) -> None:
    if not assignee_id:
        return
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == assignee_id,
        )
    )
    if not member:
        raise bad_request("The assignee must be a member of this workspace")


def _apply_update(
    db: Session,
    finding: Finding,
    payload: FindingUpdate,
    *,
    actor_label: str,
    actor_id: str,
) -> None:
    if payload.status is not None:
        apply_manual_status(
            db,
            finding,
            payload.status.value,
            actor_label=actor_label,
            reason=payload.note or "Status updated from the findings workspace",
        )
        if payload.status in {
            FindingStatus.ACCEPTED_RISK,
            FindingStatus.FALSE_POSITIVE,
            FindingStatus.OPEN,
            FindingStatus.REOPENED,
        }:
            finding.suppressed_until = None
    if payload.assignee_id is not None:
        _validate_assignee(db, finding.workspace_id, payload.assignee_id)
        finding.assignee_id = payload.assignee_id or None
    if payload.due_date is not None:
        normalized_due = as_utc(payload.due_date)
        finding.due_date = normalized_due.replace(tzinfo=None) if normalized_due else None
    if payload.labels is not None:
        labels = {label.strip()[:50] for label in payload.labels if label.strip()}
        finding.labels = sorted(labels)[:20]
    if payload.note:
        db.add(
            FindingComment(
                finding_id=finding.id,
                author_id=actor_id,
                author_label=actor_label,
                body=payload.note[:8000],
            )
        )
    finding.updated_at = utcnow()


@router.patch("/findings/{finding_id}")
def update_finding(
    finding_id: str,
    payload: FindingUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, _repository = _require_finding(db, context.user, finding_id)
    require_workspace(db, context.user, finding.workspace_id, Role.DEVELOPER)
    actor_label = context.user.name or context.user.email
    _apply_update(db, finding, payload, actor_label=actor_label, actor_id=context.user.id)
    record_audit(
        db,
        workspace_id=finding.workspace_id,
        actor=context.user,
        action="finding.updated",
        target_type="finding",
        target_id=finding.id,
        metadata=payload.model_dump(exclude_none=True, mode="json"),
        ip_address=client_ip(request),
    )
    db.commit()
    return get_finding(finding_id, context=context, db=db)


@router.patch("/workspaces/{workspace_id}/findings/bulk")
def bulk_update_findings(
    workspace_id: str,
    payload: FindingBulkUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id, Role.DEVELOPER)
    _validate_assignee(db, workspace_id, payload.assignee_id)
    findings = db.scalars(
        select(Finding).where(
            Finding.workspace_id == workspace_id, Finding.id.in_(payload.finding_ids)
        )
    ).all()
    actor_label = context.user.name or context.user.email
    update = FindingUpdate(
        status=payload.status,
        assignee_id=payload.assignee_id,
        note=payload.note,
    )
    for finding in findings:
        _apply_update(db, finding, update, actor_label=actor_label, actor_id=context.user.id)
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="finding.bulk_updated",
        target_type="finding",
        target_id=None,
        metadata={
            "count": len(findings),
            "status": payload.status.value if payload.status else None,
            "assignee_id": payload.assignee_id,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    return {"updated": len(findings), "requested": len(payload.finding_ids)}


@router.post("/findings/{finding_id}/comments", status_code=201)
def add_comment(
    finding_id: str,
    payload: CommentCreate,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, _repository = _require_finding(db, context.user, finding_id)
    require_workspace(db, context.user, finding.workspace_id)
    comment = FindingComment(
        finding_id=finding.id,
        author_id=context.user.id,
        author_label=context.user.name or context.user.email,
        body=payload.body[:8000],
    )
    db.add(comment)
    db.commit()
    return comment_dict(comment)


@router.get("/findings/{finding_id}/comments")
def list_comments(
    finding_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, _repository = _require_finding(db, context.user, finding_id)
    comments = db.scalars(
        select(FindingComment)
        .where(FindingComment.finding_id == finding.id)
        .order_by(FindingComment.created_at.asc())
        .limit(500)
    ).all()
    return {"items": [comment_dict(comment) for comment in comments]}


@router.post("/findings/{finding_id}/suppressions", status_code=201)
def create_suppression(
    finding_id: str,
    payload: SuppressionCreate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, _repository = _require_finding(db, context.user, finding_id)
    require_workspace(db, context.user, finding.workspace_id, Role.DEVELOPER)
    owner = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == finding.workspace_id,
            WorkspaceMember.user_id == payload.owner_id,
        )
    )
    if owner is None:
        raise bad_request("Suppression owner must be a member of this workspace")
    expires_at = as_utc(payload.expires_at)
    if expires_at is not None:
        expires_at = expires_at.replace(tzinfo=None)
    if expires_at is None or expires_at <= utcnow():
        raise bad_request("Suppression expiry must be in the future")
    suppression = Suppression(
        finding_id=finding.id,
        reason=payload.reason[:2000],
        scope="finding",
        created_by_id=context.user.id,
        owner_id=payload.owner_id,
        expires_at=expires_at,
    )
    db.add(suppression)
    finding.suppressed_until = expires_at
    finding.updated_at = utcnow()
    record_audit(
        db,
        workspace_id=finding.workspace_id,
        actor=context.user,
        action="finding.suppressed",
        target_type="finding",
        target_id=finding.id,
        metadata={
            "owner_id": payload.owner_id,
            "reason": payload.reason[:500],
            "expires_at": iso(expires_at),
        },
        ip_address=client_ip(request),
    )
    db.commit()
    return {
        "id": suppression.id,
        "reason": suppression.reason,
        "owner_id": suppression.owner_id,
        "expires_at": iso(suppression.expires_at),
        "created_at": iso(suppression.created_at),
    }


@router.post("/findings/{finding_id}/remediation-verifications", status_code=202)
def request_remediation_verification(
    finding_id: str,
    payload: RemediationVerificationCreate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, repository = _require_finding(db, context.user, finding_id)
    require_workspace(db, context.user, finding.workspace_id, Role.DEVELOPER)
    scanner = finding.category
    if scanner not in {"dependency", "secret", "sast"}:
        raise bad_request("This finding has no supported scanner for verification")
    if repository.status not in {"ready", "scanned"}:
        raise bad_request("The repository must finish indexing before verification")
    active_scan = db.scalar(
        select(Scan).where(
            Scan.repository_id == repository.id,
            Scan.status.in_(["queued", "running"]),
        )
    )
    if active_scan:
        raise bad_request("A scan is already queued or running for this repository")
    from repozen.services.repositories import latest_snapshot

    snapshot = latest_snapshot(db, repository.id)
    if snapshot is None or snapshot.status != "ready":
        raise bad_request("The repository must finish indexing before verification")
    scan = Scan(
        workspace_id=repository.workspace_id,
        repository_id=repository.id,
        commit_sha=snapshot.commit_sha,
        trigger="remediation_verification",
        status="queued",
        scanners=[scanner],
        created_by_id=context.user.id,
        stats={},
    )
    db.add(scan)
    db.flush()
    verification = RemediationVerification(
        finding_id=finding.id,
        workspace_id=finding.workspace_id,
        repository_id=repository.id,
        scan_id=scan.id,
        requested_by_id=context.user.id,
        note=(payload.note or "").strip(),
    )
    db.add(verification)
    db.flush()
    record_audit(
        db,
        workspace_id=finding.workspace_id,
        actor=context.user,
        action="finding.remediation_verification_requested",
        target_type="finding",
        target_id=finding.id,
        metadata={"verification_id": verification.id, "scan_id": scan.id, "scanner": scanner},
        ip_address=client_ip(request),
    )
    job = enqueue_job(
        db,
        job_type="run_scan",
        payload={"scan_id": scan.id},
        workspace_id=repository.workspace_id,
        repository_id=repository.id,
        created_by_id=context.user.id,
        message="Queued for remediation verification",
    )
    return {
        "id": verification.id,
        "finding_id": finding.id,
        "scan_id": scan.id,
        "status": verification.status,
        "scanner": scanner,
        "job_id": job.id,
    }


@router.get("/findings/{finding_id}/remediation-verifications")
def list_remediation_verifications(
    finding_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, _repository = _require_finding(db, context.user, finding_id)
    verifications = db.scalars(
        select(RemediationVerification)
        .where(RemediationVerification.finding_id == finding.id)
        .order_by(RemediationVerification.created_at.desc())
        .limit(100)
    ).all()
    return {
        "items": [
            {
                "id": item.id,
                "scan_id": item.scan_id,
                "status": item.status,
                "evidence": item.evidence or {},
                "note": item.note,
                "created_at": iso(item.created_at),
                "completed_at": iso(item.completed_at),
            }
            for item in verifications
        ]
    }


@router.get("/findings/{finding_id}/history")
def get_finding_history(
    finding_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, _repository = _require_finding(db, context.user, finding_id)
    history = db.scalars(
        select(FindingStateHistory)
        .where(FindingStateHistory.finding_id == finding.id)
        .order_by(FindingStateHistory.created_at.desc())
        .limit(100)
    ).all()
    occurrences = db.scalars(
        select(FindingOccurrence)
        .where(FindingOccurrence.finding_id == finding.id)
        .order_by(FindingOccurrence.created_at.desc())
        .limit(50)
    ).all()
    return {
        "finding_id": finding.id,
        "current_status": finding.status,
        "history": [state_history_dict(entry) for entry in history],
        "occurrences": [
            {
                "id": occ.id,
                "scan_id": occ.scan_id,
                "commit_sha": occ.commit_sha,
                "path": occ.path,
                "start_line": occ.start_line,
                "end_line": occ.end_line,
                "created_at": iso(occ.created_at),
            }
            for occ in occurrences
        ],
    }


@router.delete("/findings/{finding_id}/suppressions/{suppression_id}")
def revoke_suppression(
    finding_id: str,
    suppression_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    finding, _repository = _require_finding(db, context.user, finding_id)
    require_workspace(db, context.user, finding.workspace_id, Role.DEVELOPER)
    suppression = db.get(Suppression, suppression_id)
    if not suppression or suppression.finding_id != finding.id:
        raise not_found("Suppression")
    now = utcnow()
    suppression.revoked_at = now
    active_expiries = [
        expiry
        for expiry in db.scalars(
            select(Suppression.expires_at).where(
                Suppression.finding_id == finding.id,
                Suppression.id != suppression.id,
                Suppression.revoked_at.is_(None),
                Suppression.expires_at > now,
            )
        ).all()
        if expiry is not None
    ]
    finding.suppressed_until = max(active_expiries) if active_expiries else None
    finding.updated_at = now
    record_audit(
        db,
        workspace_id=finding.workspace_id,
        actor=context.user,
        action="finding.suppression_revoked",
        target_type="finding",
        target_id=finding.id,
        metadata={"suppression_id": suppression.id},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"ok": True}


@router.get("/workspaces/{workspace_id}/assignees")
def list_assignees(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    rows = db.execute(
        select(User, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(User.name.asc(), User.email.asc())
    ).all()
    return {
        "items": [
            {**user_dict(user), "role": role}
            for user, role in rows
        ]
    }
