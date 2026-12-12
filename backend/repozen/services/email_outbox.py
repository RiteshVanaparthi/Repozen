"""Encrypted transactional email outbox with durable, bounded retries."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, event, or_, select
from sqlalchemy.orm import Session

from repozen.config import get_settings
from repozen.db import session_scope, utcnow
from repozen.jobs.queue import create_job, dispatch_job
from repozen.logging_setup import get_logger
from repozen.models import EmailOutbox, Job
from repozen.security import decrypt_secret, encrypt_secret
from repozen.services.email import (
    EmailDeliveryError,
    send_transactional_email,
    validate_email_headers,
)

logger = get_logger("repozen.email_outbox")

MAX_EMAIL_BODY_CHARS = 50_000
MAX_OUTBOX_BATCH = 100
STALE_SENDING_AFTER = timedelta(minutes=15)


@event.listens_for(Session, "after_commit")
def _dispatch_committed_email_jobs(session: Session) -> None:
    """Dispatch persisted email jobs only after the transaction commits."""
    job_ids = session.info.pop("repozen_email_job_ids", [])
    for job_id in job_ids:
        try:
            dispatch_job(job_id)
        except Exception:
            # The database job remains recoverable by the worker reconciliation loop.
            logger.exception("Could not dispatch email outbox job %s", job_id)


@event.listens_for(Session, "after_rollback")
def _discard_rolled_back_email_jobs(session: Session) -> None:
    if not session.in_transaction():
        session.info.pop("repozen_email_job_ids", None)


def queue_transactional_email(
    db: Session,
    *,
    to: str,
    subject: str,
    body: str,
    purpose: str,
    workspace_id: str | None = None,
    related_id: str | None = None,
    dedupe_key: str | None = None,
) -> EmailOutbox:
    """Add an encrypted message and its worker job to the caller's transaction."""
    settings = get_settings()
    if not settings.email_configured:
        raise EmailDeliveryError("Transactional email is not configured")
    if len(body) > MAX_EMAIL_BODY_CHARS:
        raise EmailDeliveryError("Transactional email content is too large")
    validate_email_headers(to=to, subject=subject)
    if dedupe_key:
        existing = db.scalar(select(EmailOutbox).where(EmailOutbox.dedupe_key == dedupe_key))
        if existing:
            return existing

    message = json.dumps(
        {"to": to, "subject": subject, "body": body},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    outbox = EmailOutbox(
        workspace_id=workspace_id,
        purpose=purpose[:40],
        related_id=related_id[:100] if related_id else None,
        dedupe_key=dedupe_key[:300] if dedupe_key else None,
        encrypted_payload=encrypt_secret(message),
        status="queued",
        attempts=0,
        max_attempts=8,
        next_attempt_at=utcnow(),
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(outbox)
    db.flush()
    job, _ = create_job(
        db,
        job_type="deliver_email",
        payload={"outbox_id": outbox.id},
        workspace_id=workspace_id,
        message="Queued email delivery",
        dedupe=False,
    )
    outbox.job_id = job.id
    db.info.setdefault("repozen_email_job_ids", []).append(job.id)
    return outbox


def cancel_pending_email(db: Session, *, purpose: str, related_id: str) -> int:
    """Discard unsent messages whose reset/invitation token has been superseded."""
    rows = db.scalars(
        select(EmailOutbox).where(
            EmailOutbox.purpose == purpose,
            EmailOutbox.related_id == related_id,
            EmailOutbox.status.in_(["queued", "retrying"]),
        )
    ).all()
    for outbox in rows:
        outbox.status = "cancelled"
        outbox.encrypted_payload = None
        outbox.last_error = "Delivery cancelled because its token is no longer valid"
        outbox.updated_at = utcnow()
    return len(rows)


def deliver_email_outbox(db: Session, outbox_id: str) -> dict[str, Any]:
    """Send a single queued message and persist delivery or retry state."""
    outbox = db.scalar(
        select(EmailOutbox).where(EmailOutbox.id == outbox_id).with_for_update()
    )
    if outbox is None:
        return {"status": "missing"}
    if outbox.status != "queued":
        return {"status": outbox.status}

    outbox.status = "sending"
    outbox.attempts += 1
    attempt = outbox.attempts
    outbox.updated_at = utcnow()
    db.commit()

    payload = decrypt_secret(outbox.encrypted_payload)
    message: object = None
    if payload:
        try:
            message = json.loads(payload)
        except (TypeError, ValueError):
            message = None
    if not isinstance(message, dict) or not all(
        isinstance(message.get(field), str) for field in ("to", "subject", "body")
    ):
        _mark_dead(db, outbox, "Stored email payload is invalid")
        return {"status": "dead", "attempts": attempt}

    try:
        send_transactional_email(
            to=message["to"], subject=message["subject"], body=message["body"]
        )
    except EmailDeliveryError as exc:
        now = utcnow()
        outbox.last_error = str(exc)[:300]
        outbox.updated_at = now
        if attempt >= outbox.max_attempts:
            outbox.status = "dead"
            outbox.encrypted_payload = None
        else:
            delay_seconds = min(30 * (2 ** (attempt - 1)), 6 * 60 * 60)
            outbox.status = "retrying"
            outbox.next_attempt_at = now + timedelta(seconds=delay_seconds)
        db.commit()
        logger.warning(
            "Email outbox %s delivery failed on attempt %s/%s (%s)",
            outbox.id,
            attempt,
            outbox.max_attempts,
            outbox.status,
        )
        return {"status": outbox.status, "attempts": attempt}

    outbox.status = "sent"
    outbox.encrypted_payload = None
    outbox.last_error = None
    outbox.sent_at = utcnow()
    outbox.updated_at = outbox.sent_at
    db.commit()
    return {"status": "sent", "attempts": attempt}


def _mark_dead(db: Session, outbox: EmailOutbox, reason: str) -> None:
    outbox.status = "dead"
    outbox.last_error = reason[:300]
    outbox.encrypted_payload = None
    outbox.updated_at = utcnow()
    db.commit()
    logger.error("Email outbox %s was discarded after payload validation failure", outbox.id)


def recover_due_email_outbox() -> int:
    """Queue due retries and recover deliveries interrupted by worker crashes."""
    now = utcnow()
    stale_before = now - STALE_SENDING_AFTER
    queued = 0
    with session_scope() as db:
        rows = db.scalars(
            select(EmailOutbox)
            .where(
                or_(
                    and_(EmailOutbox.status == "retrying", EmailOutbox.next_attempt_at <= now),
                    and_(EmailOutbox.status == "sending", EmailOutbox.updated_at <= stale_before),
                    EmailOutbox.status == "queued",
                )
            )
            .order_by(EmailOutbox.next_attempt_at.asc())
            .limit(MAX_OUTBOX_BATCH)
            .with_for_update(skip_locked=True)
        ).all()
        for outbox in rows:
            if outbox.status == "retrying" and outbox.next_attempt_at > now:
                continue
            if outbox.status == "sending":
                if outbox.attempts >= outbox.max_attempts:
                    outbox.status = "dead"
                    outbox.last_error = "Delivery worker stopped unexpectedly"
                    outbox.encrypted_payload = None
                    outbox.updated_at = now
                    continue
                outbox.status = "retrying"
                outbox.next_attempt_at = now
                outbox.last_error = "Delivery worker stopped unexpectedly"
                outbox.updated_at = now
            elif outbox.status == "queued":
                current_job = db.get(Job, outbox.job_id) if outbox.job_id else None
                if current_job and current_job.status in {"queued", "running"}:
                    continue
            job, _ = create_job(
                db,
                job_type="deliver_email",
                payload={"outbox_id": outbox.id},
                workspace_id=outbox.workspace_id,
                message="Retrying email delivery",
                dedupe=False,
            )
            outbox.status = "queued"
            outbox.job_id = job.id
            outbox.next_attempt_at = now
            outbox.updated_at = now
            db.info.setdefault("repozen_email_job_ids", []).append(job.id)
            queued += 1
        db.commit()
    return queued
