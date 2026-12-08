"""Repository onboarding, indexing, explorer and scanning integration tests."""

from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient

from repozen.jobs.queue import wait_for_job
from tests.conftest import csrf_headers, register, workspace_id

API = "/api/v1"


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


SAMPLE_FILES = {
    ".gitignore": "node_modules/\n*.log\n",
    "README.md": "# Demo\n\nA small sample repository.\n",
    "requirements.txt": "flask==3.0.0\nrequests>=2.31.0\n",
    "package.json": '{"name": "demo", "dependencies": {"express": "^4.19.2"}}',
    "app/main.py": (
        "import os\n"
        "from flask import Flask\n\n"
        "app = Flask(__name__)\n\n"
        "class Greeter:\n"
        "    def greet(self, name):\n"
        "        return f'Hello {name}'\n\n"
        "def handler(user_input):\n"
        "    return eval(user_input)\n"
    ),
    "app/settings.py": 'API_KEY = "Xk9mQ2vLp7Rt4Wz8Bn3Yc6"\n',
    "static/app.js": (
        "import express from 'express';\n"
        "const app = express();\n"
        "function hello() { return 'hello'; }\n"
    ),
    "node_modules/ignored.js": "should not be indexed\n",
}


def onboard(client: TestClient, ws: str) -> dict:
    response = client.post(
        f"{API}/workspaces/{ws}/repositories/upload",
        files={"file": ("demo.zip", make_zip(SAMPLE_FILES), "application/zip")},
        data={"name": "Demo"},
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_repository_upload_index_and_explore(client: TestClient) -> None:
    data = register(client)
    ws = workspace_id(data)
    payload = onboard(client, ws)
    job = wait_for_job(payload["job"]["id"], timeout=60)
    assert job is not None
    assert job.status == "succeeded", job.error
    repo_id = payload["repository"]["id"]

    response = client.get(f"{API}/repositories/{repo_id}")
    assert response.status_code == 200
    repo = response.json()
    assert repo["status"] == "ready"
    assert repo["latest_snapshot"]["stats"]["file_count"] >= 6
    assert "Python" in repo["languages"]

    tree = client.get(f"{API}/repositories/{repo_id}/tree").json()
    names = {item["path"] for item in tree["tree"]}
    assert "app" in names
    assert all("node_modules" not in item["path"] for item in tree["tree"])

    files = client.get(f"{API}/repositories/{repo_id}/files").json()
    assert any(item["path"] == "app/main.py" for item in files["items"])
    assert all("node_modules" not in item["path"] for item in files["items"])

    content = client.get(
        f"{API}/repositories/{repo_id}/file", params={"path": "app/main.py"}
    ).json()
    assert "def handler" in content["content"]
    assert any(symbol["name"] == "Greeter" for symbol in content["symbols"])

    symbols = client.get(f"{API}/repositories/{repo_id}/symbols").json()
    assert any(symbol["name"] == "greet" for symbol in symbols["items"])

    search = client.get(
        f"{API}/repositories/{repo_id}/search", params={"q": "Greeter"}
    ).json()
    assert search["count"] >= 1
    assert "Greeter" in search["items"][0]["snippet"]

    architecture = client.get(f"{API}/repositories/{repo_id}/architecture").json()
    assert architecture["overview"]["file_count"] >= 6
    assert any(
        framework in {"Flask", "Express"} for framework in architecture["overview"]["frameworks"]
    )

    dependencies = client.get(f"{API}/repositories/{repo_id}/dependencies").json()
    names = {item["name"] for item in dependencies["items"]}
    assert "flask" in names
    assert "express" in names
    assert dependencies["stats"]["total"] >= 3


def test_scan_produces_secret_and_sast_findings(client: TestClient) -> None:
    data = register(client)
    ws = workspace_id(data)
    payload = onboard(client, ws)
    job = wait_for_job(payload["job"]["id"], timeout=60)
    assert job and job.status == "succeeded", job.error if job else "job missing"
    repo_id = payload["repository"]["id"]

    response = client.post(
        f"{API}/repositories/{repo_id}/scans", json={}, headers=csrf_headers(client)
    )
    assert response.status_code == 202, response.text
    scan_payload = response.json()
    scan_job = wait_for_job(scan_payload["job"]["id"], timeout=60)
    assert scan_job is not None
    assert scan_job.status == "succeeded", scan_job.error

    scan = client.get(f"{API}/scans/{scan_payload['scan']['id']}").json()
    assert scan["status"] == "succeeded"
    assert scan["stats"]["new_findings"] >= 2
    assert scan["stats"]["by_severity"].get("critical", 0) >= 1 or scan["stats"][
        "by_severity"
    ].get("high", 0) >= 1

    findings = client.get(f"{API}/repositories/{repo_id}/findings").json()
    categories = {item["category"] for item in findings["items"]}
    assert "secret" in categories
    assert "sast" in categories

    secret = next(item for item in findings["items"] if item["category"] == "secret")
    detail = client.get(f"{API}/findings/{secret['id']}").json()
    assert "Xk9mQ2" not in detail["evidence"].get("snippet", "")
    assert detail["scanner"] in {"builtin-secrets", "gitleaks"}

    updated = client.patch(
        f"{API}/findings/{secret['id']}",
        json={"status": "in_review", "assignee_id": data["user"]["id"], "note": "Triaged"},
        headers=csrf_headers(client),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "in_review"
    assert updated.json()["assignee"]["id"] == data["user"]["id"]
    assert any(comment["body"] == "Triaged" for comment in updated.json()["comments"])

    stats = client.get(f"{API}/workspaces/{ws}/findings/stats").json()
    assert stats["active"] >= 2


def test_repository_requires_membership(client: TestClient) -> None:
    first = register(client, email="first@example.com")
    ws = workspace_id(first)
    payload = onboard(client, ws)
    job = wait_for_job(payload["job"]["id"], timeout=60)
    assert job and job.status == "succeeded", job.error if job else "job missing"
    repo_id = payload["repository"]["id"]

    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    register(client, email="second@example.com", name="Second")
    response = client.get(f"{API}/repositories/{repo_id}")
    assert response.status_code == 404
