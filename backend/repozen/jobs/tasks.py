"""Job execution entry points. Must remain importable by RQ workers."""

from __future__ import annotations

from repozen.db import session_scope, utcnow
from repozen.jobs.context import JobCancelled, JobContext, job_error_message
from repozen.logging_setup import get_logger
from repozen.models import Job

logger = get_logger("repozen.jobs")


def _scan_after_index(db, repository_id: str, ctx: JobContext) -> dict:
    from repozen.models import Repository, Scan, Workspace
    from repozen.scanners.pipeline import run_scan

    repository = db.get(Repository, repository_id)
    if repository is None:
        return {"status": "skipped", "reason": "repository_missing"}
    workspace = db.get(Workspace, repository.workspace_id)
    configured = (workspace.settings or {}).get("scanners") if workspace else {}
    scanners = [
        name
        for name in ("dependency", "secret", "sast")
        if not isinstance(configured, dict) or configured.get(name, True)
    ]
    if not scanners:
        return {"status": "skipped", "reason": "all_scanners_disabled"}
    scan = Scan(
        workspace_id=repository.workspace_id,
        repository_id=repository.id,
        commit_sha=repository.last_indexed_commit,
        trigger="push",
        status="queued",
        scanners=scanners,
        created_by_id=None,
        stats={},
    )
    db.add(scan)
    db.commit()
    return run_scan(db, scan.id, ctx=ctx)


def execute_job(job_id: str) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if not job:
            return
        if job.status in {"succeeded", "failed", "cancelled"}:
            return
        if job.status == "running":
            # Prevent duplicate delivery from executing concurrently.
            logger.warning("job %s is already running; skipping duplicate", job_id)
            return
        job.status = "running"
        job.started_at = utcnow()
        job.attempts += 1
        job.progress = 1
        job.message = "Starting"
        job.error = None
        db.commit()

        ctx = JobContext(db, job.id)
        try:
            if job.type == "index_repository":
                from repozen.indexing.pipeline import index_repository

                result = index_repository(
                    db,
                    job.payload["repository_id"],
                    ctx=ctx,
                    force=bool(job.payload.get("force", False)),
                )
                if job.payload.get("scan_after"):
                    result = {
                        **result,
                        "scan": _scan_after_index(
                            db, job.payload["repository_id"], ctx
                        ),
                    }
            elif job.type == "run_scan":
                from repozen.scanners.pipeline import run_scan

                result = run_scan(db, job.payload["scan_id"], ctx=ctx)
            else:
                raise ValueError(f"Unknown job type: {job.type}")
            ctx.update(100, "Completed")
            job = db.get(Job, job.id)
            if job:
                job.status = "succeeded"
                job.progress = 100
                job.message = "Completed"
                job.result = result if isinstance(result, dict) else {"result": result}
                job.finished_at = utcnow()
                db.commit()
            logger.info("job %s succeeded", job_id)
        except JobCancelled:
            db.rollback()
            cancelled_job = db.get(Job, job_id)
            if cancelled_job:
                cancelled_job.status = "cancelled"
                cancelled_job.message = "Cancelled"
                cancelled_job.finished_at = utcnow()
                db.commit()
            logger.info("job %s cancelled", job_id)
        except Exception as exc:
            db.rollback()
            failed_job = db.get(Job, job_id)
            message = job_error_message(exc)
            if failed_job:
                failed_job.status = "failed"
                failed_job.error = message[:2000]
                failed_job.message = "Failed"
                failed_job.finished_at = utcnow()
                db.commit()
            logger.exception("job %s failed", job_id)
