"""Job creation and dispatch.

Inline execution (default in development/tests) runs jobs in a bounded thread
pool. Production uses RQ with Redis. Job state is always persisted in the
database so progress and failures are visible regardless of the runner.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.config import get_settings
from repozen.db import session_scope, utcnow
from repozen.errors import ApiError
from repozen.logging_setup import get_logger
from repozen.models import Job

logger = get_logger("repozen.jobs")

_executor: ThreadPoolExecutor | None = None
_executor_lock = threading.Lock()


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    with _executor_lock:
        if _executor is None:
            settings = get_settings()
            _executor = ThreadPoolExecutor(
                max_workers=max(1, settings.inline_job_workers),
                thread_name_prefix="repozen-job",
            )
        return _executor


def create_job(
    db: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    workspace_id: str | None = None,
    repository_id: str | None = None,
    created_by_id: str | None = None,
    message: str = "Queued",
    dedupe_key: str | None = None,
    dedupe: bool = True,
) -> tuple[Job, bool]:
    if dedupe and repository_id:
        existing_jobs = db.scalars(
            select(Job)
            .where(
                Job.repository_id == repository_id,
                Job.type == job_type,
                Job.status.in_(["queued", "running"]),
            )
            .order_by(Job.created_at.desc())
        ).all()
        for existing in existing_jobs:
            existing_key = (existing.payload or {}).get("_dedupe_key")
            if existing_key == dedupe_key:
                return existing, False
    job_payload = dict(payload)
    if dedupe_key is not None:
        job_payload["_dedupe_key"] = dedupe_key
    job = Job(
        type=job_type,
        payload=job_payload,
        workspace_id=workspace_id,
        repository_id=repository_id,
        created_by_id=created_by_id,
        status="queued",
        message=message,
    )
    db.add(job)
    db.flush()
    return job, True


def dispatch_job(job_id: str) -> None:
    """Dispatch after the creating transaction has been committed."""
    settings = get_settings()
    if settings.job_queue == "rq":
        try:
            import redis
            from rq import Queue
            from rq.exceptions import DuplicateJobError
            from rq.job import JobStatus
            from rq.registry import CanceledJobRegistry, FailedJobRegistry, FinishedJobRegistry

            connection = redis.Redis.from_url(settings.redis_url)
            queue = Queue(connection=connection, default_timeout=settings.job_timeout_seconds)
            with session_scope() as db:
                job = db.get(Job, job_id)
                if job is None or job.status != "queued":
                    return
                rq_job_id = f"repozen-{job.id}-{job.attempts}"
            existing = queue.fetch_job(rq_job_id)
            if existing is not None:
                existing_status = existing.get_status()
                if existing_status in {
                    JobStatus.QUEUED,
                    JobStatus.STARTED,
                    JobStatus.DEFERRED,
                    JobStatus.SCHEDULED,
                }:
                    logger.info("RQ job %s is already active; skipping dispatch", rq_job_id)
                    return
                registry_type = {
                    JobStatus.FAILED: FailedJobRegistry,
                    JobStatus.FINISHED: FinishedJobRegistry,
                    JobStatus.CANCELED: CanceledJobRegistry,
                }.get(existing_status)
                if registry_type:
                    registry_type(queue=queue).remove(existing)
                existing.delete()
            try:
                queue.enqueue(
                    "repozen.jobs.tasks.execute_job",
                    job_id,
                    job_id=rq_job_id,
                    job_timeout=settings.job_timeout_seconds,
                    failure_ttl=7 * 24 * 3600,
                )
            except DuplicateJobError:
                # Another API/worker process won the race after fetch_job().
                logger.info("RQ job %s was dispatched concurrently", rq_job_id)
            return
        except Exception:
            logger.exception("failed to enqueue RQ job; marking job failed")
            with session_scope() as db:
                job = db.get(Job, job_id)
                if job:
                    job.status = "failed"
                    job.error = "Job queue unavailable (Redis/RQ)"
                    job.finished_at = utcnow()
                    db.commit()
            return
    _get_executor().submit(_inline_execute, job_id)


def _inline_execute(job_id: str) -> None:
    from repozen.jobs.tasks import execute_job

    try:
        execute_job(job_id)
    except Exception:
        logger.exception("inline job %s crashed", job_id)


def enqueue_job(
    db: Session,
    *,
    job_type: str,
    payload: dict[str, Any],
    workspace_id: str | None = None,
    repository_id: str | None = None,
    created_by_id: str | None = None,
    message: str = "Queued",
    dedupe_key: str | None = None,
    dedupe: bool = True,
) -> Job:
    job, created = create_job(
        db,
        job_type=job_type,
        payload=payload,
        workspace_id=workspace_id,
        repository_id=repository_id,
        created_by_id=created_by_id,
        message=message,
        dedupe_key=dedupe_key,
        dedupe=dedupe,
    )
    db.commit()
    if created:
        dispatch_job(job.id)
    return job


def wait_for_job(job_id: str, timeout: float = 60.0) -> Job | None:
    """Test/dev helper that polls a persisted job until completion."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with session_scope() as db:
            job = db.get(Job, job_id)
            if job is not None:
                db.expunge(job)
            if job is None:
                return None
            if job.status in {"succeeded", "failed", "cancelled"}:
                return job
        time.sleep(0.05)
    return None


def recover_interrupted_jobs() -> int:
    """Mark jobs left running by a crashed inline process as failed."""
    with session_scope() as db:
        jobs = db.scalars(select(Job).where(Job.status == "running")).all()
        for job in jobs:
            job.status = "failed"
            job.error = "Job was interrupted by a service restart"
            job.finished_at = utcnow()
        db.commit()
        return len(jobs)


def cancel_job(db: Session, job: Job) -> Job:
    if job.status in {"succeeded", "failed", "cancelled"}:
        raise ApiError(409, "job_finished", "This job has already finished")
    job.cancel_requested = True
    if job.status == "queued":
        job.status = "cancelled"
        job.finished_at = utcnow()
    db.commit()
    return job
