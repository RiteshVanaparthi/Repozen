"""End-to-end critical user journey test against the sample fixture repository."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from conftest import csrf_headers, register
from fastapi.testclient import TestClient

from repozen.jobs.queue import wait_for_job

API = "/api/v1"
FIXTURE_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "sample-repo"


def _zip_fixture() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(FIXTURE_DIR.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(FIXTURE_DIR).as_posix())
    return buf.getvalue()


def test_critical_e2e_journey_and_isolation(client: TestClient, monkeypatch) -> None:
    # 1. Register user and create a second workspace
    reg = register(client, email="lead@example.com", name="Tech Lead")
    hdrs = csrf_headers(client)
    ws_create = client.post(
        f"{API}/workspaces",
        json={"name": "Security Audit", "description": "Critical journey workspace"},
        headers=hdrs,
    )
    assert ws_create.status_code == 201
    ws_id = ws_create.json()["id"]

    # 2. Upload sample fixture ZIP
    upload = client.post(
        f"{API}/workspaces/{ws_id}/repositories/upload",
        files={"file": ("sample-repo.zip", _zip_fixture(), "application/zip")},
        data={"name": "Sample Repo"},
        headers=hdrs,
    )
    assert upload.status_code == 202
    repo_id = upload.json()["repository"]["id"]
    idx_job = wait_for_job(upload.json()["job"]["id"], timeout=30)
    assert idx_job and idx_job.status == "succeeded"

    # 3. Verify explorer files, symbols, search, architecture, and dependencies
    assert client.get(f"{API}/repositories/{repo_id}/tree").status_code == 200
    syms = client.get(
        f"{API}/repositories/{repo_id}/symbols", params={"q": "Greeter"}
    ).json()
    assert any(item["name"] == "Greeter" for item in syms["items"])
    search = client.get(
        f"{API}/repositories/{repo_id}/search", params={"q": "shell=True"}
    ).json()
    assert search["count"] >= 1
    deps = client.get(f"{API}/repositories/{repo_id}/dependencies").json()
    assert deps["stats"]["total"] >= 5

    # 4. Run security scan
    scan = client.post(
        f"{API}/repositories/{repo_id}/scans", json={}, headers=hdrs
    ).json()
    scan_job = wait_for_job(scan["job"]["id"], timeout=30)
    assert scan_job and scan_job.status == "succeeded"

    # 5. Review and triage finding
    findings = client.get(f"{API}/workspaces/{ws_id}/findings").json()["items"]
    assert len(findings) >= 2
    target = findings[0]
    triaged = client.patch(
        f"{API}/findings/{target['id']}",
        json={
            "status": "in_review",
            "assignee_id": reg["user"]["id"],
            "note": "Assigned during E2E triage",
        },
        headers=hdrs,
    )
    assert triaged.status_code == 200
    assert triaged.json()["status"] == "in_review"

    # 6. Configure mock local AI and ask cited question
    client.put(
        f"{API}/workspaces/{ws_id}/ai/config",
        json={"provider": "ollama", "model": "llama3.1"},
        headers=hdrs,
    )
    monkeypatch.setattr(
        "repozen.services.ai._call_provider",
        lambda _cfg, _msgs: (
            "Greeter.greet greets the caller [C1].",
            "ollama",
            "llama3.1",
        ),
    )
    ai_res = client.post(
        f"{API}/workspaces/{ws_id}/ai/answer",
        json={"repository_id": repo_id, "question": "How does Greeter greet callers?"},
        headers=hdrs,
    )
    assert ai_res.status_code == 200
    assert len(ai_res.json()["citations"]) >= 1

    # 7. Export SARIF report
    sarif = client.post(
        f"{API}/workspaces/{ws_id}/exports",
        json={"format": "sarif", "repository_id": repo_id},
        headers=hdrs,
    )
    assert sarif.status_code == 200
    assert sarif.json()["version"] == "2.1.0"

    # 8. Verify user from another workspace cannot access repository or findings
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    register(client, email="outsider@example.com", name="Outsider")
    assert client.get(f"{API}/repositories/{repo_id}").status_code == 404
    assert client.get(f"{API}/findings/{target['id']}").status_code == 404
