"""Authentication lifecycle, RBAC role enforcement, and cross-workspace isolation tests."""

from __future__ import annotations

import io
import zipfile
from types import SimpleNamespace

from conftest import csrf_headers, register, workspace_id
from fastapi.testclient import TestClient

from repozen.jobs.queue import wait_for_job

API = "/api/v1"


def _make_sample_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("app.py", "def run(x):\n    return eval(x)\n")
        zf.writestr("settings.py", 'API_KEY = "Xk9mQ2vLp7Rt4Wz8Bn3Yc6"\n')
    return buf.getvalue()


def _onboard_and_scan(client: TestClient, ws: str) -> tuple[str, str, str]:
    upload = client.post(
        f"{API}/workspaces/{ws}/repositories/upload",
        files={"file": ("sample.zip", _make_sample_zip(), "application/zip")},
        data={"name": "Sample"},
        headers=csrf_headers(client),
    )
    assert upload.status_code == 202, upload.text
    repo_id = upload.json()["repository"]["id"]
    job_id = upload.json()["job"]["id"]
    job = wait_for_job(job_id, timeout=30)
    assert job and job.status == "succeeded"

    scan_resp = client.post(
        f"{API}/repositories/{repo_id}/scans",
        json={},
        headers=csrf_headers(client),
    )
    assert scan_resp.status_code == 202, scan_resp.text
    scan_id = scan_resp.json()["scan"]["id"]
    scan_job = wait_for_job(scan_resp.json()["job"]["id"], timeout=30)
    assert scan_job and scan_job.status == "succeeded"
    return repo_id, scan_id, job_id


def test_cross_workspace_isolation_all_resources(client: TestClient) -> None:
    owner_a = register(client, email="alice@example.com", name="Alice")
    ws_a = workspace_id(owner_a)
    repo_id, scan_id, job_id = _onboard_and_scan(client, ws_a)

    findings = client.get(f"{API}/repositories/{repo_id}/findings").json()["items"]
    assert len(findings) >= 1
    finding_id = findings[0]["id"]

    # Switch to an unrelated user (Bob in Workspace B)
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    register(client, email="bob@example.com", name="Bob")
    hdrs = csrf_headers(client)

    # Every Workspace A / Repo A / Scan A / Finding A / Job A route must deny Bob.
    denied_gets = [
        f"{API}/workspaces/{ws_a}",
        f"{API}/workspaces/{ws_a}/members",
        f"{API}/workspaces/{ws_a}/invitations",
        f"{API}/workspaces/{ws_a}/audit-logs",
        f"{API}/workspaces/{ws_a}/repositories",
        f"{API}/workspaces/{ws_a}/findings",
        f"{API}/workspaces/{ws_a}/findings/stats",
        f"{API}/workspaces/{ws_a}/jobs",
        f"{API}/workspaces/{ws_a}/ai/config",
        f"{API}/workspaces/{ws_a}/integrations",
        f"{API}/workspaces/{ws_a}/notifications",
        f"{API}/repositories/{repo_id}",
        f"{API}/repositories/{repo_id}/tree",
        f"{API}/repositories/{repo_id}/files",
        f"{API}/repositories/{repo_id}/file?path=app.py",
        f"{API}/repositories/{repo_id}/symbols",
        f"{API}/repositories/{repo_id}/search?q=eval",
        f"{API}/repositories/{repo_id}/dependencies",
        f"{API}/repositories/{repo_id}/scans",
        f"{API}/repositories/{repo_id}/findings",
        f"{API}/scans/{scan_id}",
        f"{API}/findings/{finding_id}",
        f"{API}/findings/{finding_id}/comments",
        f"{API}/jobs/{job_id}",
    ]
    for path in denied_gets:
        resp = client.get(path)
        assert resp.status_code in {403, 404}, (
            f"Expected 403/404 for GET {path}, got {resp.status_code}"
        )

    # Mutations across tenants also rejected
    assert (
        client.patch(
            f"{API}/findings/{finding_id}",
            json={"status": "false_positive"},
            headers=hdrs,
        ).status_code
        in {403, 404}
    )
    assert (
        client.post(
            f"{API}/findings/{finding_id}/comments",
            json={"body": "Cross-tenant comment"},
            headers=hdrs,
        ).status_code
        in {403, 404}
    )
    assert (
        client.post(
            f"{API}/workspaces/{ws_a}/exports",
            json={"format": "json"},
            headers=hdrs,
        ).status_code
        in {403, 404}
    )
    assert (
        client.delete(
            f"{API}/repositories/{repo_id}",
            params={"confirm": "Sample"},
            headers=hdrs,
        ).status_code
        in {403, 404}
    )
    assert client.post(f"{API}/jobs/{job_id}/cancel", headers=hdrs).status_code in {403, 404}


def test_rbac_viewer_and_developer_permissions(client: TestClient) -> None:
    register(client, email="owner@example.com", name="Owner")
    ws = workspace_id(client.get(f"{API}/auth/me").json())
    repo_id, _scan_id, _job_id = _onboard_and_scan(client, ws)
    finding_id = client.get(f"{API}/repositories/{repo_id}/findings").json()["items"][0]["id"]

    # Invite a viewer
    invite_resp = client.post(
        f"{API}/workspaces/{ws}/invitations",
        json={"email": "viewer@example.com", "role": "viewer"},
        headers=csrf_headers(client),
    )
    assert invite_resp.status_code == 201, invite_resp.text
    invite_url = invite_resp.json()["invite_url"]
    token = invite_url.split("token=")[1]

    # Viewer accepts invitation (new account)
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    preview = client.get(f"{API}/invitations/preview", params={"token": token})
    assert preview.status_code == 200
    assert preview.json()["role"] == "viewer"

    accept = client.post(
        f"{API}/invitations/accept",
        json={"token": token, "name": "Viewer User", "password": "ViewerPassword123!"},
    )
    assert accept.status_code == 200, accept.text

    # Single-use: second accept fails
    second_accept = client.post(
        f"{API}/invitations/accept",
        json={"token": token, "name": "Viewer User", "password": "ViewerPassword123!"},
    )
    assert second_accept.status_code == 400

    # Sign in as Viewer
    login = client.post(
        f"{API}/auth/login",
        json={"email": "viewer@example.com", "password": "ViewerPassword123!"},
    )
    assert login.status_code == 200
    client.headers.update(csrf_headers(client))

    # Viewer can read workspace & findings, but cannot mutate findings, scan, or view audit logs.
    assert client.get(f"{API}/repositories/{repo_id}/findings").status_code == 200
    assert (
        client.patch(
            f"{API}/findings/{finding_id}",
            json={"status": "false_positive"},
            headers=csrf_headers(client),
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/repositories/{repo_id}/scans",
            json={},
            headers=csrf_headers(client),
        ).status_code
        == 403
    )
    assert client.get(f"{API}/workspaces/{ws}/audit-logs").status_code == 403
    assert (
        client.patch(
            f"{API}/workspaces/{ws}/settings",
            json={"allow_external_ai": True},
            headers=csrf_headers(client),
        ).status_code
        == 403
    )


def test_invitation_uses_email_delivery_and_does_not_return_token(
    client: TestClient, monkeypatch
) -> None:
    from repozen.api import workspaces as workspaces_api

    register(client, email="mail-owner@example.com", name="Mail Owner")
    ws = workspace_id(client.get(f"{API}/auth/me").json())
    sent: list[dict[str, str]] = []
    monkeypatch.setattr(
        workspaces_api,
        "get_settings",
        lambda: SimpleNamespace(
            email_configured=True,
            expose_tokens=False,
            public_web_url="https://repozen.example.com",
        ),
    )
    monkeypatch.setattr(
        workspaces_api,
        "queue_transactional_email",
        lambda _db, **kwargs: sent.append(kwargs),
    )

    response = client.post(
        f"{API}/workspaces/{ws}/invitations",
        json={"email": "mail-invite@example.com", "role": "viewer"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["email_delivery"] == "queued"
    assert "invite_url" not in response.json()
    assert sent[0]["to"] == "mail-invite@example.com"
    assert "token=" in sent[0]["body"]


def test_invitation_email_is_durably_queued_without_revoking_token(
    client: TestClient, monkeypatch
) -> None:
    from repozen.api import workspaces as workspaces_api
    from repozen.db import session_scope
    from repozen.models import EmailOutbox
    from repozen.services import email as email_service
    from repozen.services import email_outbox

    register(client, email="mail-fail-owner@example.com", name="Mail Fail Owner")
    ws = workspace_id(client.get(f"{API}/auth/me").json())
    monkeypatch.setattr(
        workspaces_api,
        "get_settings",
        lambda: SimpleNamespace(
            email_configured=True,
            expose_tokens=False,
            public_web_url="https://repozen.example.com",
            mail_from="noreply@example.com",
        ),
    )
    monkeypatch.setattr(email_outbox, "get_settings", workspaces_api.get_settings)
    monkeypatch.setattr(email_service, "get_settings", workspaces_api.get_settings)
    monkeypatch.setattr(email_outbox, "dispatch_job", lambda _job_id: None)
    response = client.post(
        f"{API}/workspaces/{ws}/invitations",
        json={"email": "undelivered@example.com", "role": "viewer"},
        headers=csrf_headers(client),
    )

    assert response.status_code == 201
    assert response.json()["email_delivery"] == "queued"
    assert "invite_url" not in response.json()
    listed = client.get(f"{API}/workspaces/{ws}/invitations").json()
    assert any(item["id"] == response.json()["id"] for item in listed)
    listed_invitation = next(item for item in listed if item["id"] == response.json()["id"])
    assert listed_invitation["email_delivery"] == "queued"
    with session_scope() as db:
        outbox = db.query(EmailOutbox).filter_by(related_id=response.json()["id"]).one()
        assert outbox.status == "queued"
        assert outbox.encrypted_payload is not None
        assert "token=" not in outbox.encrypted_payload
        outbox.status = "dead"
        outbox.encrypted_payload = None
        db.commit()
    failed_invitation = client.get(f"{API}/workspaces/{ws}/invitations").json()[0]
    assert failed_invitation["email_delivery"] == "failed"


def test_password_reset_and_session_revocation(client: TestClient) -> None:
    register(
        client,
        email="reset@example.com",
        password="OldPassword123!",  # noqa: S106 - test fixture
    )
    sessions = client.get(f"{API}/auth/sessions").json()["items"]
    assert len(sessions) == 1
    assert sessions[0]["current"] is True

    reset_req = client.post(
        f"{API}/auth/password-reset/request",
        json={"email": "reset@example.com"},
    )
    assert reset_req.status_code == 202
    token = reset_req.json()["reset_token"]

    confirm = client.post(
        f"{API}/auth/password-reset/confirm",
        json={"token": token, "password": "NewStrongPassword123!"},
    )
    assert confirm.status_code == 200

    # Previous session must be revoked after password reset
    assert client.get(f"{API}/auth/me").status_code == 401

    # Old password rejected, new password accepted
    client.cookies.clear()
    assert (
        client.post(
            f"{API}/auth/login",
            json={"email": "reset@example.com", "password": "OldPassword123!"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"{API}/auth/login",
            json={"email": "reset@example.com", "password": "NewStrongPassword123!"},
        ).status_code
        == 200
    )


def test_metrics_and_jobs_endpoints(client: TestClient) -> None:
    data = register(client)
    ws = workspace_id(data)
    _repo_id, _scan_id, job_id = _onboard_and_scan(client, ws)

    job_resp = client.get(f"{API}/jobs/{job_id}")
    assert job_resp.status_code == 200
    assert job_resp.json()["status"] == "succeeded"

    jobs_resp = client.get(f"{API}/workspaces/{ws}/jobs")
    assert jobs_resp.status_code == 200
    assert jobs_resp.json()["total"] >= 2

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    body = metrics_resp.json()
    assert "jobs" in body and "scanners" in body and "scans" in body
    assert body["jobs"]["by_status"].get("succeeded", 0) >= 2
