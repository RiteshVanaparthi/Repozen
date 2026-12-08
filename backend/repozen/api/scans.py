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
from repozen.models import Job, Scan
from repozen.schemas import ScanCreate
from repozen.serializers import job_dict, scan_dict
from repozen.services.access import require_repository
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
