"""Background job status, workspace listing, and cancellation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, get_auth_context
from repozen.constants import Role
from repozen.db import get_db
from repozen.errors import ApiError, not_found
from repozen.jobs.queue import cancel_job, enqueue_job
from repozen.models import Job, Scan
from repozen.serializers import job_dict
from repozen.services.access import require_repository, require_workspace
from repozen.services.audit import record_audit

router = APIRouter(tags=["jobs"])
RETRYABLE_JOB_TYPES = {"index_repository", "run_scan"}


@router.get("/workspaces/{workspace_id}/jobs")
def list_workspace_jobs(
    workspace_id: str,
    status_filter: str = Query(default="", alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    stmt = select(Job).where(Job.workspace_id == workspace_id)
    if status_filter:
        stmt = stmt.where(Job.status == status_filter)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    jobs = db.scalars(
        stmt.order_by(Job.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [job_dict(job) for job in jobs],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/jobs/{job_id}")
def get_job(
    job_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    job = db.get(Job, job_id)
    if not job or not job.workspace_id:
        raise not_found("Job")
    require_workspace(db, context.user, job.workspace_id)
    return job_dict(job)


@router.post("/jobs/{job_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
def cancel_workspace_job(
    job_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    job = db.get(Job, job_id)
    if not job or not job.workspace_id:
        raise not_found("Job")
    require_workspace(db, context.user, job.workspace_id, Role.DEVELOPER)
    cancel_job(db, job)
    record_audit(
        db,
        workspace_id=job.workspace_id,
        actor=context.user,
        action="job.cancelled",
        target_type="job",
        target_id=job.id,
        metadata={"job_type": job.type},
        ip_address=client_ip(request),
    )
    db.commit()
    return job_dict(job)


@router.post("/jobs/{job_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_workspace_job(
    job_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    failed_job = db.get(Job, job_id)
    if not failed_job or not failed_job.workspace_id:
        raise not_found("Job")
    require_workspace(db, context.user, failed_job.workspace_id, Role.DEVELOPER)
    if failed_job.status != "failed":
        raise ApiError(409, "job_not_failed", "Only failed jobs can be retried")
    if failed_job.type not in RETRYABLE_JOB_TYPES:
        raise ApiError(409, "job_not_retryable", "This job type cannot be retried")
    if failed_job.type == "index_repository":
        payload_repository_id = failed_job.payload.get("repository_id")
        if (
            not isinstance(payload_repository_id, str)
            or payload_repository_id != failed_job.repository_id
        ):
            raise not_found("Job")
    retry_payload = dict(failed_job.payload)
    retry_scan: Scan | None = None
    if failed_job.type == "run_scan":
        scan_id = failed_job.payload.get("scan_id")
        failed_scan = db.get(Scan, scan_id) if isinstance(scan_id, str) else None
        if (
            failed_scan is None
            or failed_scan.workspace_id != failed_job.workspace_id
            or failed_scan.repository_id != failed_job.repository_id
        ):
            raise not_found("Job")
        if failed_scan.status not in {"queued", "running", "failed"}:
            raise ApiError(
                409,
                "scan_not_retryable",
                "Only an unfinished or failed scan can be retried",
            )
        active_scan_job = db.scalar(
            select(Job.id)
            .where(
                Job.repository_id == failed_job.repository_id,
                Job.type == "run_scan",
                Job.status.in_(["queued", "running"]),
            )
            .limit(1)
        )
        if active_scan_job:
            raise ApiError(
                409,
                "job_already_active",
                "A scan job is already active for this repository",
            )
        retry_scan = Scan(
            workspace_id=failed_scan.workspace_id,
            repository_id=failed_scan.repository_id,
            commit_sha=failed_scan.commit_sha,
            trigger=failed_scan.trigger,
            status="queued",
            scanners=list(failed_scan.scanners),
            stats={},
            created_by_id=context.user.id,
        )
        db.add(retry_scan)
        db.flush()
        retry_payload = {"scan_id": retry_scan.id}
    if failed_job.repository_id:
        repository, _ = require_repository(
            db, context.user, failed_job.repository_id, Role.DEVELOPER
        )
        if repository.workspace_id != failed_job.workspace_id:
            raise not_found("Job")

    retry = enqueue_job(
        db,
        job_type=failed_job.type,
        payload=retry_payload,
        workspace_id=failed_job.workspace_id,
        repository_id=failed_job.repository_id,
        created_by_id=context.user.id,
        message=f"Retry of failed job {failed_job.id}",
        dedupe=failed_job.type != "run_scan",
    )
    record_audit(
        db,
        workspace_id=failed_job.workspace_id,
        actor=context.user,
        action="job.retry_requested",
        target_type="job",
        target_id=failed_job.id,
        metadata={
            "job_type": failed_job.type,
            "retry_job_id": retry.id,
            "retry_scan_id": retry_scan.id if retry_scan else None,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    result = job_dict(retry)
    result["retry_of"] = failed_job.id
    return result
