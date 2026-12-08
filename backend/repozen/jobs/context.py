"""Job execution context and cancellation support."""

from __future__ import annotations

from sqlalchemy.orm import Session

from repozen.db import utcnow
from repozen.errors import ApiError
from repozen.models import Job


class JobCancelled(Exception):
    pass


class JobContext:
    """Updates persisted job progress and checks for cancellation."""

    def __init__(self, db: Session, job_id: str | None) -> None:
        self.db = db
        self.job_id = job_id

    @property
    def job(self) -> Job | None:
        return self.db.get(Job, self.job_id) if self.job_id else None

    def update(self, progress: int, message: str = "") -> None:
        job = self.job
        if job is None:
            return
        if job.cancel_requested:
            job.status = "cancelled"
            job.finished_at = utcnow()
            self.db.commit()
            raise JobCancelled()
        job.progress = max(0, min(100, progress))
        if message:
            job.message = message[:500]
        self.db.commit()

    def check(self) -> None:
        self.update(self.job.progress if self.job else 0)


class NullJobContext(JobContext):
    def __init__(self) -> None:
        self.db = None  # type: ignore[assignment]
        self.job_id = None

    def update(self, progress: int, message: str = "") -> None:
        return None


def ensure_not_cancelled(db: Session, job_id: str | None) -> None:
    if not job_id:
        return
    job = db.get(Job, job_id)
    if job and job.cancel_requested:
        job.status = "cancelled"
        job.finished_at = utcnow()
        db.commit()
        raise JobCancelled()


def mark_job_cancelled(db: Session, job_id: str) -> None:
    job = db.get(Job, job_id)
    if job and job.status not in {"succeeded", "failed", "cancelled"}:
        job.status = "cancelled"
        job.finished_at = utcnow()
        db.commit()


def job_error_message(exc: Exception) -> str:
    from repozen.security import safe_exception_message

    if isinstance(exc, ApiError):
        return exc.message
    return safe_exception_message(exc)
