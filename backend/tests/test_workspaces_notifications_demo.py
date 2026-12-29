"""Workspace management, notifications, audit logs, GitHub integration API, and demo seeding."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from conftest import csrf_headers, register, synthetic_github_token, workspace_id
from fastapi.testclient import TestClient

from repozen.config import get_settings
from repozen.db import session_scope
from repozen.demo import seed_demo_workspace
from repozen.jobs.queue import wait_for_job
from repozen.models import Job, Repository, Scan
from repozen.services.notifications import notify_workspace

API = "/api/v1"


def test_workspace_crud_settings_audit_and_notifications(client: TestClient) -> None:
    reg = register(client, email="wsowner@example.com", name="WS Owner")
    ws = workspace_id(reg)
    hdrs = csrf_headers(client)

    # List & update workspace + settings
    listed = client.get(f"{API}/workspaces").json()["items"]
    assert any(item["id"] == ws for item in listed)

    updated = client.patch(
        f"{API}/workspaces/{ws}",
        json={"name": "Renamed Workspace", "description": "Updated desc"},
        headers=hdrs,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed Workspace"

    settings = client.patch(
        f"{API}/workspaces/{ws}/settings",
        json={
            "scanners": {"dependency": True, "secret": True, "sast": True},
            "notify_severity": "medium",
            "retention_days": 90,
            "allow_external_ai": True,
        },
        headers=hdrs,
    )
    assert settings.status_code == 200
    assert settings.json()["settings"]["allow_external_ai"] is True

    # Audit log captures workspace updates
    audit = client.get(f"{API}/workspaces/{ws}/audit-logs")
    assert audit.status_code == 200
    assert any(entry["action"] == "workspace.settings_updated" for entry in audit.json()["items"])

    # Create a workspace notification and exercise notifications API
    from repozen.db import session_scope

    with session_scope() as db:
        created = notify_workspace(
            db,
            workspace_id=ws,
            notification_type="new_findings",
            title="High finding detected",
            body="Review finding details",
            level="high",
            dedupe_key="notif-test-1",
        )
        db.commit()
        assert created == 1

    notifs = client.get(f"{API}/notifications").json()
    assert notifs["unread"] == 1
    nid = notifs["items"][0]["id"]

    assert client.post(f"{API}/notifications/{nid}/read", headers=hdrs).status_code == 200
    assert client.get(f"{API}/notifications?unread_only=true").json()["unread"] == 0
    assert client.put(
        f"{API}/notifications/settings",
        json={"notify_severity": "critical", "email_enabled": False},
        headers=hdrs,
    ).status_code == 200
    assert client.get(f"{API}/notifications/settings").json()["notify_severity"] == "critical"
    assert client.delete(f"{API}/notifications/{nid}", headers=hdrs).status_code == 200

    # Delete newly created workspace with confirmation slug
    created_ws = client.post(
        f"{API}/workspaces",
        json={"name": "Temp WS"},
        headers=hdrs,
    ).json()
    assert (
        client.delete(
            f"{API}/workspaces/{created_ws['id']}",
            params={"confirm": created_ws["slug"]},
            headers=hdrs,
        ).status_code
        == 200
    )


def test_notification_settings_report_email_configuration(client: TestClient, monkeypatch) -> None:
    from types import SimpleNamespace

    from repozen.api import notifications as notification_api

    register(client, email="preference@example.com", name="Preference User")
    monkeypatch.setattr(
        notification_api,
        "get_settings",
        lambda: SimpleNamespace(email_configured=True),
    )
    settings = client.get(f"{API}/notifications/settings")
    assert settings.status_code == 200
    assert settings.json()["email_configured"] is True
    updated = client.put(
        f"{API}/notifications/settings",
        json={"notify_severity": "medium", "email_enabled": True},
        headers=csrf_headers(client),
    )
    assert updated.status_code == 200
    assert updated.json()["email_enabled"] is True
    assert updated.json()["notify_severity"] == "medium"

def test_failed_job_retry_preserves_original_and_audits_new_job(
    client: TestClient, monkeypatch
) -> None:
    reg = register(client, email="retry-owner@example.com", name="Retry Owner")
    ws = workspace_id(reg)
    headers = csrf_headers(client)
    from repozen.db import session_scope

    with session_scope() as db:
        repository = Repository(
            workspace_id=ws,
            provider="upload",
            owner="",
            name="retry-fixture",
            full_name="local/retry-fixture",
            visibility="private",
        )
        db.add(repository)
        db.flush()
        scan = Scan(
            workspace_id=ws,
            repository_id=repository.id,
            commit_sha="a" * 40,
            trigger="manual",
            status="failed",
            scanners=["dependency"],
            stats={},
        )
        db.add(scan)
        db.flush()
        scan_id = scan.id
        failed = Job(
            workspace_id=ws,
            type="run_scan",
            repository_id=repository.id,
            status="failed",
            payload={"scan_id": scan_id},
            message="Failed",
            error="Temporary scanner failure",
        )
        db.add(failed)
        db.commit()
        failed_id = failed.id

    dispatches: list[str] = []
    monkeypatch.setattr("repozen.jobs.queue.dispatch_job", lambda job_id: dispatches.append(job_id))
    response = client.post(f"{API}/jobs/{failed_id}/retry", headers=headers)

    assert response.status_code == 202, response.text
    retry = response.json()
    assert retry["retry_of"] == failed_id
    assert retry["id"] != failed_id
    assert retry["status"] == "queued"
    assert dispatches == [retry["id"]]
    with session_scope() as db:
        original = db.get(Job, failed_id)
        retried = db.get(Job, retry["id"])
        assert original is not None and original.status == "failed"
        assert retried is not None and retried.payload["scan_id"] != scan_id
        original_scan = db.get(Scan, scan_id)
        retry_scan = db.get(Scan, retried.payload["scan_id"])
        assert original_scan is not None and original_scan.status == "failed"
        assert retry_scan is not None and retry_scan.status == "queued"

    audit = client.get(f"{API}/workspaces/{ws}/audit-logs")
    assert audit.status_code == 200
    assert any(
        entry["action"] == "job.retry_requested" and entry["target_id"] == failed_id
        for entry in audit.json()["items"]
    )

    retry_again = client.post(f"{API}/jobs/{retry['id']}/retry", headers=headers)
    assert retry_again.status_code == 409


def test_github_integration_connect_update_disconnect(
    client: TestClient, monkeypatch
) -> None:
    reg = register(client, email="ghadmin@example.com", name="GH Admin")
    ws = workspace_id(reg)
    hdrs = csrf_headers(client)

    monkeypatch.setattr(
        "repozen.api.integrations.get_authenticated_user",
        lambda _tok: {"login": "octo-bot", "name": "Octo", "scopes": ["repo"]},
    )
    monkeypatch.setattr(
        "repozen.api.integrations.list_repositories",
        lambda _tok, limit=200: [
            {
                "id": "101",
                "full_name": "octo/app",
                "private": True,
                "default_branch": "main",
                "description": "Demo",
                "html_url": "https://github.com/octo/app",
                "updated_at": "2026-01-01T00:00:00Z",
                "language": "Python",
            }
        ],
    )

    conn = client.post(
        f"{API}/workspaces/{ws}/integrations/github",
        json={
            "token": synthetic_github_token(),
            "auto_scan": True,
            "post_pr_summary": False,
        },
        headers={**hdrs, "Host": "spoof.invalid"},
    )
    assert conn.status_code == 200, conn.text
    assert conn.json()["connected"] is True
    assert conn.json()["webhook_secret"]
    assert conn.json()["webhook_url"] == (
        f"{get_settings().public_web_url}{API}/webhooks/github"
    )

    repos = client.get(f"{API}/workspaces/{ws}/integrations/github/repositories")
    assert repos.status_code == 200
    assert repos.json()["items"][0]["full_name"] == "octo/app"

    upd = client.patch(
        f"{API}/workspaces/{ws}/integrations/github",
        json={"post_pr_summary": True},
        headers=hdrs,
    )
    assert upd.status_code == 200
    assert upd.json()["post_pr_summary"] is True

    disc = client.delete(f"{API}/workspaces/{ws}/integrations/github", headers=hdrs)
    assert disc.status_code == 200


def test_demo_seeding_creates_indexed_demo_workspace(client: TestClient) -> None:
    seed_demo_workspace()
    from sqlalchemy import select

    from repozen.db import session_scope

    with session_scope() as db:
        job = db.scalar(select(Job).order_by(Job.created_at.desc()).limit(1))
        assert job is not None
        job_id = job.id
    done = wait_for_job(job_id, timeout=30)
    assert done and done.status == "succeeded"


def test_trace_context_and_health_metrics_headers(client: TestClient) -> None:
    resp = client.get(
        "/healthz",
        headers={"traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("X-Trace-ID") == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert resp.headers.get("X-Request-ID")

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    payload = metrics.json()
    assert payload["service"] == "repozen-api"
    assert "jobs" in payload
    assert "queue_depth" in payload["jobs"]


def test_metrics_expose_stale_jobs_and_scanner_statuses(client: TestClient) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    running_age = timedelta(seconds=get_settings().job_timeout_seconds + 10)
    with session_scope() as db:
        db.add(
            Job(
                type="index_repository",
                status="queued",
                payload={},
                created_at=now - timedelta(minutes=10),
            )
        )
        db.add(
            Job(
                type="run_scan",
                status="running",
                payload={},
                created_at=now - running_age,
                started_at=now - running_age,
            )
        )
        db.commit()

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    jobs = metrics.json()["jobs"]
    assert jobs["by_type_status"]["index_repository"]["queued"] == 1
    assert jobs["oldest_queued_age_seconds"] >= 300
    assert jobs["stuck_queued_count"] == 1
    assert jobs["oldest_running_age_seconds"] >= get_settings().job_timeout_seconds
    assert jobs["stuck_running_count"] == 1
    assert "scanner_runs_by_status" in metrics.json()["scans"]


def test_request_correlation_headers_are_bounded_and_security_headers_survive_rejection(
    client: TestClient,
) -> None:
    unsafe_headers = client.get(
        "/healthz",
        headers={
            "X-Request-ID": "request-id-" + "a" * 80,
            "X-Trace-ID": "trace id with spaces",
        },
    )
    assert unsafe_headers.status_code == 200
    assert unsafe_headers.headers["X-Request-ID"] != "request-id-" + "a" * 80
    assert len(unsafe_headers.headers["X-Request-ID"]) <= 64
    assert unsafe_headers.headers["X-Trace-ID"] != "trace id with spaces"

    denied = client.post(
        f"{API}/auth/logout", headers={"Origin": "https://attacker.example"}
    )
    assert denied.status_code == 403
    assert denied.headers["X-Content-Type-Options"] == "nosniff"
    assert denied.headers["X-Frame-Options"] == "DENY"
    assert denied.headers["X-Trace-ID"]
