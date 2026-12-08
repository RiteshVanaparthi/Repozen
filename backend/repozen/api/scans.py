"""Scan scheduling, status and cancellation API routes."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, enforce_rate_limit, get_auth_context
from repozen.constants import Role, ScanStatus
from repozen.db import get_db, utcnow
from repozen.errors import ApiError, bad_request, conflict, not_found
from repozen.jobs.queue import cancel_job, enqueue_job
from repozen.models import Finding, FindingOccurrence, Job, Repository, Scan
from repozen.schemas import ScanCreate
from repozen.serializers import finding_summary, job_dict, scan_dict
from repozen.services.access import require_repository, require_workspace
from repozen.services.audit import record_audit
from repozen.services.repositories import latest_snapshot, scan_with_runs

router = APIRouter(tags=["scans"])

DEFAULT_SCANNERS = ["dependency", "secret", "sast"]


def _selected_scanners(workspace_settings: dict, requested: Sequence[str] | None) -> list[str]:
    configured = (workspace_settings or {}).get("scanners")
    workspace_disabled: set[str] = set()
    if isinstance(configured, dict):
        workspace_disabled = {name for name, enabled in configured.items() if not enabled}
    selected = requested or DEFAULT_SCANNERS
    return [
        name for name in DEFAULT_SCANNERS if name in selected and name not in workspace_disabled
    ]


@router.post(
    "/repositories/{repository_id}/scans",
    status_code=status.HTTP_202_ACCEPTED,
)
def create_scan(
    repository_id: str,
    payload: ScanCreate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, access = require_repository(db, context.user, repository_id, Role.DEVELOPER)
    enforce_rate_limit(request, "scan-create", limit=30, window=3600)
    if repo.status not in {"ready", "scanned"}:
        raise conflict("The repository must finish indexing before it can be scanned")
    snapshot = latest_snapshot(db, repo.id)
    if snapshot is None or snapshot.status != "ready":
        raise conflict("The repository must finish indexing before it can be scanned")
    active = db.scalar(
        select(Scan)
        .where(
            Scan.repository_id == repo.id,
            Scan.status.in_([ScanStatus.QUEUED.value, ScanStatus.RUNNING.value]),
        )
        .order_by(Scan.created_at.desc())
    )
    if active:
        raise conflict("A scan is already queued or running for this repository")
    selected = _selected_scanners(access.workspace.settings or {}, payload.scanners)
    if not selected:
        raise bad_request("All selected scanners are disabled for this workspace")
    scan = Scan(
        workspace_id=repo.workspace_id,
        repository_id=repo.id,
        commit_sha=snapshot.commit_sha,
        trigger=payload.trigger,
        status=ScanStatus.QUEUED.value,
        scanners=selected,
        created_by_id=context.user.id,
        stats={},
    )
    db.add(scan)
    db.flush()
    record_audit(
        db,
        workspace_id=repo.workspace_id,
        actor=context.user,
        action="scan.created",
        target_type="scan",
        target_id=scan.id,
        metadata={"repository": repo.full_name, "scanners": selected},
        ip_address=client_ip(request),
    )
    job = enqueue_job(
        db,
        job_type="run_scan",
        payload={"scan_id": scan.id},
        workspace_id=repo.workspace_id,
        repository_id=repo.id,
        created_by_id=context.user.id,
        message="Queued for scanning",
    )
    return {"scan": scan_dict(scan), "job": job_dict(job)}


@router.get("/repositories/{repository_id}/scans")
def list_scans(
    repository_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    scans = db.scalars(
        select(Scan)
        .where(Scan.repository_id == repo.id)
        .order_by(Scan.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [scan_dict(scan) for scan in scans],
        "page": page,
        "page_size": page_size,
    }


@router.get("/repositories/{repository_id}/scans/compare")
def compare_scans(
    repository_id: str,
    base: str = Query(..., description="Base scan ID"),
    head: str = Query(..., description="Head scan ID"),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    base_scan = db.get(Scan, base)
    head_scan = db.get(Scan, head)
    if (
        not base_scan
        or not head_scan
        or base_scan.repository_id != repo.id
        or head_scan.repository_id != repo.id
    ):
        raise not_found("Scan")

    base_occ = set(
        db.scalars(
            select(FindingOccurrence.finding_id).where(FindingOccurrence.scan_id == base_scan.id)
        ).all()
    )
    head_occ = set(
        db.scalars(
            select(FindingOccurrence.finding_id).where(FindingOccurrence.scan_id == head_scan.id)
        ).all()
    )
    all_ids = base_occ | head_occ
    findings_by_id = {
        f.id: f
        for f in db.scalars(select(Finding).where(Finding.id.in_(all_ids))).all()
    } if all_ids else {}

    new_ids = sorted(head_occ - base_occ)
    resolved_ids = sorted(base_occ - head_occ)
    common_ids = sorted(base_occ & head_occ)

    new_items = []
    reopened_items = []
    for fid in new_ids:
        f = findings_by_id.get(fid)
        if not f:
            continue
        summary = finding_summary(f, repo.full_name)
        if f.status == "reopened":
            reopened_items.append(summary)
        else:
            new_items.append(summary)

    resolved_items = [
        finding_summary(findings_by_id[fid], repo.full_name)
        for fid in resolved_ids
        if fid in findings_by_id
    ]
    unchanged_items = [
        finding_summary(findings_by_id[fid], repo.full_name)
        for fid in common_ids
        if fid in findings_by_id
    ]
    return {
        "base_scan": scan_dict(base_scan),
        "head_scan": scan_dict(head_scan),
        "summary": {
            "new": len(new_items),
            "reopened": len(reopened_items),
            "resolved": len(resolved_items),
            "unchanged": len(unchanged_items),
        },
        "new": new_items,
        "reopened": reopened_items,
        "resolved": resolved_items,
        "unchanged": unchanged_items,
    }


@router.get("/workspaces/{workspace_id}/trends")
def workspace_scan_trends(
    workspace_id: str,
    limit: int = Query(20, ge=1, le=100),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    scans = list(
        db.scalars(
            select(Scan)
            .where(
                Scan.workspace_id == workspace_id,
                Scan.status == ScanStatus.SUCCEEDED.value,
            )
            .order_by(Scan.created_at.desc())
            .limit(limit)
        ).all()
    )
    repo_ids = {s.repository_id for s in scans}
    repos = {
        r.id: r.full_name
        for r in db.scalars(select(Repository).where(Repository.id.in_(repo_ids))).all()
    } if repo_ids else {}
    points = []
    for s in reversed(scans):
        stats = s.stats or {}
        by_sev = stats.get("by_severity") or {}
        points.append(
            {
                "scan_id": s.id,
                "repository_id": s.repository_id,
                "repository_name": repos.get(s.repository_id, ""),
                "commit_sha": s.commit_sha,
                "created_at": s.created_at.isoformat() + "Z",
                "new_findings": int(stats.get("new_findings", 0)),
                "fixed_findings": int(stats.get("fixed_findings", 0)),
                "critical": int(by_sev.get("critical", 0)),
                "high": int(by_sev.get("high", 0)),
                "medium": int(by_sev.get("medium", 0)),
                "low": int(by_sev.get("low", 0)),
            }
        )
    return {"items": points}


@router.get("/scans/{scan_id}")
def get_scan(
    scan_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    scan = db.get(Scan, scan_id)
    if not scan:
        raise not_found("Scan")
    require_repository(db, context.user, scan.repository_id)
    return scan_with_runs(db, scan)


@router.post("/scans/{scan_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
def cancel_scan(
    scan_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    scan = db.get(Scan, scan_id)
    if not scan:
        raise not_found("Scan")
    repo, _access = require_repository(db, context.user, scan.repository_id, Role.DEVELOPER)
    if scan.status not in {ScanStatus.QUEUED.value, ScanStatus.RUNNING.value}:
        raise ApiError(409, "scan_finished", "This scan has already finished")
    jobs = db.scalars(
        select(Job)
        .where(
            Job.repository_id == repo.id,
            Job.type == "run_scan",
            Job.status.in_(["queued", "running"]),
        )
        .order_by(Job.created_at.desc())
    ).all()
    cancelled_job = False
    for job in jobs:
        if (job.payload or {}).get("scan_id") != scan.id:
            continue
        try:
            cancel_job(db, job)
            cancelled_job = True
        except ApiError:
            pass
    if scan.status == ScanStatus.QUEUED.value:
        scan.status = ScanStatus.CANCELLED.value
        scan.finished_at = utcnow()
        scan.error = "Scan cancelled before it started"
        db.commit()
    record_audit(
        db,
        workspace_id=repo.workspace_id,
        actor=context.user,
        action="scan.cancelled",
        target_type="scan",
        target_id=scan.id,
        metadata={"job_cancelled": cancelled_job},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"scan": scan_dict(scan), "cancelled": True}
