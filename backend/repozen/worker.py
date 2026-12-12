"""Worker entry point.

Production (REPOZEN_JOB_QUEUE=rq):
    repozen-worker

Development alternative (database polling, no Redis):
    python -m repozen.worker --poll
"""

from __future__ import annotations

import argparse
import sys
import threading
import time

from sqlalchemy import select

from repozen.config import get_settings
from repozen.db import init_engine, session_scope
from repozen.jobs.queue import dispatch_job
from repozen.logging_setup import configure_logging, get_logger
from repozen.models import Job

logger = get_logger("repozen.worker")


def reset_stale_running_jobs(older_than_minutes: int = 45) -> int:
    from datetime import timedelta

    from repozen.db import utcnow

    cutoff = utcnow() - timedelta(minutes=older_than_minutes)
    with session_scope() as db:
        jobs = db.scalars(
            select(Job).where(Job.status == "running", Job.started_at < cutoff)
        ).all()
        for job in jobs:
            job.status = "queued"
            job.message = "Requeued after worker interruption"
            job.started_at = None
        db.commit()
        return len(jobs)


def recover_queued_jobs() -> int:
    """Reconcile database queued jobs into RQ after a worker/service restart."""
    from repozen.services.email_outbox import recover_due_email_outbox

    recover_due_email_outbox()
    with session_scope() as db:
        job_ids = db.scalars(select(Job.id).where(Job.status == "queued")).all()
    for job_id in job_ids:
        dispatch_job(job_id)
    return len(job_ids)


def _recovery_loop(stop: threading.Event, interval_seconds: int = 60) -> None:
    """Periodically requeue work orphaned by a killed RQ workhorse."""
    while not stop.wait(interval_seconds):
        try:
            reset = reset_stale_running_jobs()
            queued = recover_queued_jobs()
            if reset or queued:
                logger.info("Recovered %s stale jobs and reconciled %s queued jobs", reset, queued)
        except Exception:
            logger.exception("Job recovery sweep failed")


def poll_loop(poll_seconds: float) -> None:
    from repozen.jobs.tasks import execute_job
    from repozen.services.email_outbox import recover_due_email_outbox

    logger.info("Starting database polling worker")
    last_email_recovery = 0.0
    while True:
        now = time.monotonic()
        if now - last_email_recovery >= 60:
            try:
                recover_due_email_outbox()
            except Exception:
                logger.exception("Email outbox recovery sweep failed")
            last_email_recovery = now
        with session_scope() as db:
            job = db.scalar(
                select(Job)
                .where(Job.status == "queued")
                .order_by(Job.created_at.asc())
                .limit(1)
            )
            job_id = job.id if job else None
        if not job_id:
            time.sleep(poll_seconds)
            continue
        execute_job(job_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Repozen background worker")
    parser.add_argument("--poll", action="store_true", help="Use database polling instead of RQ")
    parser.add_argument("--burst", action="store_true", help="Process at most one job then exit")
    args = parser.parse_args()
    configure_logging()
    init_engine()
    reset_stale_running_jobs()
    settings = get_settings()
    if args.poll or settings.job_queue == "inline":
        if args.burst:
            from repozen.jobs.tasks import execute_job

            with session_scope() as db:
                job = db.scalar(
                    select(Job)
                    .where(Job.status == "queued")
                    .order_by(Job.created_at.asc())
                    .limit(1)
                )
                job_id = job.id if job else None
            if job_id:
                execute_job(job_id)
            return
        poll_loop(settings.worker_poll_seconds)
        return
    try:
        import redis
        from rq import Queue, Worker
    except ImportError:
        logger.error("RQ/Redis dependencies are not installed")
        sys.exit(1)
    connection = redis.Redis.from_url(settings.redis_url)
    queue = Queue(connection=connection, default_timeout=settings.job_timeout_seconds)
    recovered = recover_queued_jobs()
    logger.info("Reconciled %s queued jobs into RQ", recovered)
    worker = Worker([queue], connection=connection)
    logger.info("Starting RQ worker")
    stop_recovery = threading.Event()
    recovery = threading.Thread(
        target=_recovery_loop,
        args=(stop_recovery,),
        name="repozen-job-recovery",
        daemon=True,
    )
    recovery.start()
    try:
        worker.work(with_scheduler=True)
    finally:
        stop_recovery.set()
        recovery.join(timeout=5)


if __name__ == "__main__":
    main()
