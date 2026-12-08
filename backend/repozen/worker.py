"""Worker entry point.

Production (REPOZEN_JOB_QUEUE=rq):
    repozen-worker

Development alternative (database polling, no Redis):
    python -m repozen.worker --poll
"""

from __future__ import annotations

import argparse
import sys
import time

from sqlalchemy import select

from repozen.config import get_settings
from repozen.db import init_engine, session_scope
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


def poll_loop(poll_seconds: float) -> None:
    from repozen.jobs.tasks import execute_job

    logger.info("Starting database polling worker")
    while True:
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
    worker = Worker([queue], connection=connection)
    logger.info("Starting RQ worker")
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
