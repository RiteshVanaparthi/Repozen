"""Durable email outbox encryption, retry, and worker recovery behavior."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

from repozen.db import session_scope, utcnow
from repozen.models import EmailOutbox, Job
from repozen.security import decrypt_secret
from repozen.services import email as email_service
from repozen.services import email_outbox
from repozen.services.email import EmailDeliveryError


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        email_configured=True,
        mail_host="smtp.example.com",
        mail_port=587,
        mail_username="",
        mail_password="",
        mail_from="noreply@example.com",
        mail_security="starttls",
        mail_timeout_seconds=5,
        job_timeout_seconds=30,
    )


def _configure(monkeypatch) -> list[str]:
    dispatched: list[str] = []
    monkeypatch.setattr(email_outbox, "get_settings", _settings)
    monkeypatch.setattr(email_service, "get_settings", _settings)
    monkeypatch.setattr(email_outbox, "dispatch_job", dispatched.append)
    return dispatched


def _queue_email(db, *, dedupe_key: str | None = None) -> EmailOutbox:
    return email_outbox.queue_transactional_email(
        db,
        to="recipient@example.com",
        subject="Repozen notification",
        body="Private details and reset-token=value",
        purpose="test",
        dedupe_key=dedupe_key,
    )


def test_outbox_encrypts_payload_and_clears_it_after_delivery(
    client: TestClient, monkeypatch
) -> None:
    dispatched = _configure(monkeypatch)
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        email_outbox,
        "send_transactional_email",
        lambda **kwargs: sent.append((kwargs["to"], kwargs["subject"], kwargs["body"])),
    )

    with session_scope() as db:
        outbox = _queue_email(db)
        outbox_id = outbox.id
        job_id = outbox.job_id
        encrypted = outbox.encrypted_payload
        db.commit()
        assert job_id is not None
        assert encrypted is not None
        assert "recipient@example.com" not in encrypted
        assert "reset-token" not in encrypted
        assert decrypt_secret(encrypted) is not None

    from repozen.jobs.tasks import execute_job

    execute_job(job_id)
    with session_scope() as db:
        outbox = db.get(EmailOutbox, outbox_id)
        assert outbox is not None
        assert outbox.status == "sent"
        assert outbox.encrypted_payload is None

    assert len(dispatched) == 1
    assert sent == [
        (
            "recipient@example.com",
            "Repozen notification",
            "Private details and reset-token=value",
        )
    ]


def test_outbox_retries_transient_failure_and_recovers_due_delivery(
    client: TestClient, monkeypatch
) -> None:
    dispatched = _configure(monkeypatch)
    attempts = 0

    def fail_once(**_kwargs) -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise EmailDeliveryError("Transactional email delivery failed")

    monkeypatch.setattr(email_outbox, "send_transactional_email", fail_once)
    with session_scope() as db:
        outbox = _queue_email(db)
        outbox_id = outbox.id
        first_job_id = outbox.job_id
        db.commit()
        first = email_outbox.deliver_email_outbox(db, outbox_id)
        assert first == {"status": "retrying", "attempts": 1}
        assert outbox.encrypted_payload is not None
        outbox.next_attempt_at = utcnow() - timedelta(seconds=1)
        db.commit()

    assert email_outbox.recover_due_email_outbox() == 1
    with session_scope() as db:
        outbox = db.get(EmailOutbox, outbox_id)
        assert outbox is not None
        assert outbox.status == "queued"
        assert outbox.job_id != first_job_id
        job = db.get(Job, outbox.job_id)
        assert job is not None and job.status == "queued"
        result = email_outbox.deliver_email_outbox(db, outbox_id)
        assert result == {"status": "sent", "attempts": 2}
        assert outbox.status == "sent"

    assert len(dispatched) == 2
    assert attempts == 2


def test_outbox_dead_letters_after_maximum_delivery_attempts(
    client: TestClient, monkeypatch
) -> None:
    _configure(monkeypatch)
    monkeypatch.setattr(
        email_outbox,
        "send_transactional_email",
        lambda **_kwargs: (_ for _ in ()).throw(
            EmailDeliveryError("Transactional email delivery failed")
        ),
    )
    with session_scope() as db:
        outbox = _queue_email(db)
        outbox.max_attempts = 1
        db.commit()
        result = email_outbox.deliver_email_outbox(db, outbox.id)
        assert result == {"status": "dead", "attempts": 1}
        assert outbox.status == "dead"
        assert outbox.encrypted_payload is None
        assert outbox.last_error == "Transactional email delivery failed"


def test_outbox_deduplication_reuses_existing_delivery(client: TestClient, monkeypatch) -> None:
    dispatched = _configure(monkeypatch)
    with session_scope() as db:
        first = _queue_email(db, dedupe_key="notification:scan-1:user-1")
        first_id = first.id
        db.commit()
        second = _queue_email(db, dedupe_key="notification:scan-1:user-1")
        assert second.id == first_id
        db.commit()
    assert len(dispatched) == 1


def test_outbox_cancels_messages_for_superseded_tokens(client: TestClient, monkeypatch) -> None:
    _configure(monkeypatch)
    sent: list[str] = []
    monkeypatch.setattr(
        email_outbox,
        "send_transactional_email",
        lambda **_kwargs: sent.append("sent"),
    )
    with session_scope() as db:
        outbox = email_outbox.queue_transactional_email(
            db,
            to="recipient@example.com",
            subject="Reset",
            body="single-use token",
            purpose="password_reset",
            related_id="user-1",
        )
        outbox_id = outbox.id
        db.commit()
        assert email_outbox.cancel_pending_email(
            db, purpose="password_reset", related_id="user-1"
        ) == 1
        db.commit()
        result = email_outbox.deliver_email_outbox(db, outbox_id)

    assert result == {"status": "cancelled"}
    assert sent == []


def test_email_notifications_follow_user_preference_and_dedupe(
    client: TestClient, monkeypatch
) -> None:
    from conftest import register, workspace_id

    from repozen.models import User
    from repozen.services import notifications

    dispatched = _configure(monkeypatch)
    settings = SimpleNamespace(
        email_configured=True,
        public_web_url="https://repozen.example.com",
        mail_from="noreply@example.com",
    )
    monkeypatch.setattr(notifications, "get_settings", lambda: settings)
    register(client, email="notifications@example.com", name="Notifications")
    ws_id = workspace_id(client.get("/api/v1/auth/me").json())

    with session_scope() as db:
        user = db.query(User).filter_by(email="notifications@example.com").one()
        user.preferences = {"email_enabled": True, "notify_severity": "high"}
        db.commit()
        created = notifications.notify_workspace(
            db,
            workspace_id=ws_id,
            notification_type="new_findings",
            title="New high finding in sample/repository",
            body="Review findings in Repozen.",
            level="high",
            link="/repositories/repo-1?tab=findings",
            dedupe_key="scan:scan-1",
        )
        db.commit()
        assert created == 1

    with session_scope() as db:
        outbox = db.query(EmailOutbox).filter_by(workspace_id=ws_id).one()
        payload = decrypt_secret(outbox.encrypted_payload)
        assert outbox.purpose == "notification"
        assert outbox.dedupe_key == f"notification:scan:scan-1:{user.id}"
        assert payload is not None
        assert "https://repozen.example.com/repositories/repo-1?tab=findings" in payload

        user = db.query(User).filter_by(email="notifications@example.com").one()
        user.preferences = {"email_enabled": False, "notify_severity": "high"}
        notifications.notify_workspace(
            db,
            workspace_id=ws_id,
            notification_type="new_findings",
            title="Another finding",
            body="This remains an in-app notification only.",
            level="high",
            dedupe_key="scan:scan-2",
        )
        db.commit()
        assert db.query(EmailOutbox).filter_by(workspace_id=ws_id).count() == 1

    assert len(dispatched) == 1
