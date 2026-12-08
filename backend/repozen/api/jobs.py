"""Background job status, workspace listing, and cancellation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, get_auth_context
from repozen.constants import Role
from repozen.db import get_db
from repozen.errors import not_found
from repozen.jobs.queue import cancel_job
from repozen.models import Job
from repozen.serializers import job_dict
from repozen.services.access import require_workspace
from repozen.services.audit import record_audit

router = APIRouter(tags=["jobs"])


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
