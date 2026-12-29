"""Workspace security policy, suppression ownership, and remediation evidence tests."""

from __future__ import annotations

from datetime import timedelta

from conftest import csrf_headers, register, workspace_id
from fastapi.testclient import TestClient

from repozen.db import session_scope, utcnow
from repozen.models import (
    Dependency,
    Finding,
    FindingOccurrence,
    RemediationVerification,
    Repository,
    RepositorySnapshot,
    Scan,
    ScannerRun,
)
from repozen.services.remediation import complete_remediation_verifications
from repozen.services.security_policy import evaluate_scan_policy

API = "/api/v1"


def _create_finding(workspace: str, user_id: str) -> tuple[str, str]:
    with session_scope() as db:
        repository = Repository(
            workspace_id=workspace,
            provider="upload",
            owner="",
            name="policy-test",
            full_name="workspace/policy-test",
            visibility="private",
            status="ready",
            last_indexed_commit="a" * 40,
        )
        db.add(repository)
        db.flush()
        finding = Finding(
            workspace_id=workspace,
            repository_id=repository.id,
            fingerprint="b" * 64,
            category="sast",
            scanner="builtin-sast",
            rule_id="test-rule",
            title="Unsafe test pattern",
            severity="high",
            source_severity="high",
            confidence="high",
            status="open",
        )
        db.add(finding)
        db.commit()
        return repository.id, finding.id


def test_workspace_security_policy_is_validated_and_evaluated(client: TestClient) -> None:
    reg = register(client, email="policy-owner@example.com")
    workspace = workspace_id(reg)
    headers = csrf_headers(client)
    saved = client.patch(
        f"{API}/workspaces/{workspace}/settings",
        json={
            "security_policy": {
                "severity_threshold": "high",
                "blocked_licenses": [" GPL-3.0-only ", "MIT"],
                "unknown_license_is_violation": True,
                "required_scanners": ["dependency", "sast"],
            }
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["settings"]["security_policy"]["blocked_licenses"] == [
        "GPL-3.0-only",
        "MIT",
    ]

    with session_scope() as db:
        repository = Repository(
            workspace_id=workspace,
            provider="upload",
            owner="",
            name="licensed",
            full_name="workspace/licensed",
            visibility="private",
        )
        db.add(repository)
        db.flush()
        snapshot = RepositorySnapshot(
            repository_id=repository.id,
            commit_sha="c" * 40,
            status="ready",
        )
        db.add(snapshot)
        db.flush()
        db.add(
            Dependency(
                repository_id=repository.id,
                snapshot_id=snapshot.id,
                ecosystem="npm",
                name="restricted-package",
                version="1.0.0",
                direct=True,
                scope="runtime",
                manifest_path="package-lock.json",
                metadata_json={"license": "GPL-3.0-only"},
            )
        )
        scan = Scan(
            workspace_id=workspace,
            repository_id=repository.id,
            commit_sha=snapshot.commit_sha,
            status="succeeded",
            scanners=["dependency"],
            stats={},
        )
        db.add(scan)
        db.flush()
        finding = Finding(
            workspace_id=workspace,
            repository_id=repository.id,
            fingerprint="d" * 64,
            category="sast",
            scanner="builtin-sast",
            rule_id="critical-pattern",
            title="High finding",
            severity="high",
            source_severity="high",
            confidence="high",
            status="open",
        )
        db.add(finding)
        db.flush()
        db.add(
            FindingOccurrence(
                finding_id=finding.id,
                scan_id=scan.id,
                commit_sha=scan.commit_sha,
            )
        )
        db.add(
            ScannerRun(
                scan_id=scan.id,
                scanner="dependency",
                status="succeeded",
                stats={"complete": True},
            )
        )
        db.flush()

        result = evaluate_scan_policy(db, scan)
        assert result["status"] == "fail"
        assert {item["type"] for item in result["violations"]} == {
            "severity",
            "license",
            "scan_coverage",
        }
        assert result["coverage"] == {"dependency": "succeeded", "sast": "not_run"}

    invalid = client.patch(
        f"{API}/workspaces/{workspace}/settings",
        json={"security_policy": {"required_scanners": ["unknown"]}},
        headers=headers,
    )
    assert invalid.status_code == 422


def test_suppression_requires_member_owner_reason_and_future_expiry(client: TestClient) -> None:
    reg = register(client, email="suppression-owner@example.com")
    workspace = workspace_id(reg)
    owner_id = client.get(f"{API}/auth/me").json()["user"]["id"]
    _repository_id, finding_id = _create_finding(workspace, owner_id)
    headers = csrf_headers(client)
    endpoint = f"{API}/findings/{finding_id}/suppressions"

    missing_expiry = client.post(
        endpoint,
        json={"owner_id": owner_id, "reason": "Accepted until patched"},
        headers=headers,
    )
    assert missing_expiry.status_code == 422
    expired = client.post(
        endpoint,
        json={
            "owner_id": owner_id,
            "reason": "Accepted until patched",
            "expires_at": (utcnow() - timedelta(days=1)).isoformat() + "Z",
        },
        headers=headers,
    )
    assert expired.status_code == 400
    invalid_owner = client.post(
        endpoint,
        json={
            "owner_id": "not-a-workspace-member",
            "reason": "Accepted until patched",
            "expires_at": (utcnow() + timedelta(days=10)).isoformat() + "Z",
        },
        headers=headers,
    )
    assert invalid_owner.status_code == 400
    created = client.post(
        endpoint,
        json={
            "owner_id": owner_id,
            "reason": "Accepted until patched",
            "expires_at": (utcnow() + timedelta(days=10)).isoformat() + "Z",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert created.json()["owner_id"] == owner_id
    assert created.json()["expires_at"]


def test_verification_marks_fixed_only_with_successful_absence_evidence(
    client: TestClient,
) -> None:
    reg = register(client, email="verify-owner@example.com")
    workspace = workspace_id(reg)
    user_id = client.get(f"{API}/auth/me").json()["user"]["id"]
    repository_id, finding_id = _create_finding(workspace, user_id)
    with session_scope() as db:
        scan = Scan(
            workspace_id=workspace,
            repository_id=repository_id,
            commit_sha="e" * 40,
            status="succeeded",
            scanners=["sast"],
            stats={},
        )
        db.add(scan)
        db.flush()
        db.add(
            ScannerRun(
                scan_id=scan.id,
                scanner="sast",
                status="succeeded",
                stats={"complete": True, "detectors": ["builtin-sast"]},
            )
        )
        verification = RemediationVerification(
            finding_id=finding_id,
            workspace_id=workspace,
            repository_id=repository_id,
            scan_id=scan.id,
            requested_by_id=user_id,
            status="pending",
        )
        db.add(verification)
        db.flush()
        complete_remediation_verifications(db, scan)
        db.commit()
        assert verification.status == "not_detected"
        assert verification.evidence["absent"] is True
        assert db.get(Finding, finding_id).status == "fixed"
        verification_id = verification.id

    listed = client.get(f"{API}/findings/{finding_id}/remediation-verifications")
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == verification_id
    assert listed.json()["items"][0]["status"] == "not_detected"
    audit = client.get(f"{API}/workspaces/{workspace}/audit-logs")
    assert audit.status_code == 200
    assert any(
        entry["action"] == "finding.remediation_verification_completed"
        and entry["metadata"]["verification_id"] == verification_id
        for entry in audit.json()["items"]
    )

    with session_scope() as db:
        finding = Finding(
            workspace_id=workspace,
            repository_id=repository_id,
            fingerprint="f" * 64,
            category="sast",
            scanner="builtin-sast",
            rule_id="still-there",
            title="Still present",
            severity="medium",
            source_severity="medium",
            confidence="high",
            status="open",
        )
        db.add(finding)
        db.flush()
        scan = Scan(
            workspace_id=workspace,
            repository_id=repository_id,
            commit_sha="f" * 40,
            status="succeeded",
            scanners=["sast"],
            stats={},
        )
        db.add(scan)
        db.flush()
        db.add(
            ScannerRun(
                scan_id=scan.id,
                scanner="sast",
                status="succeeded",
                stats={"complete": True, "detectors": ["builtin-sast"]},
            )
        )
        db.add(
            FindingOccurrence(
                finding_id=finding.id,
                scan_id=scan.id,
                commit_sha=scan.commit_sha,
            )
        )
        verification = RemediationVerification(
            finding_id=finding.id,
            workspace_id=workspace,
            repository_id=repository_id,
            scan_id=scan.id,
            requested_by_id=user_id,
            status="pending",
        )
        db.add(verification)
        db.flush()
        complete_remediation_verifications(db, scan)
        db.commit()
        assert verification.status == "still_present"
        assert verification.evidence["absent"] is False
        assert finding.status == "open"


def test_incomplete_rerun_is_inconclusive_and_does_not_fix_finding(client: TestClient) -> None:
    reg = register(client, email="verify-incomplete@example.com")
    workspace = workspace_id(reg)
    user_id = client.get(f"{API}/auth/me").json()["user"]["id"]
    repository_id, finding_id = _create_finding(workspace, user_id)
    with session_scope() as db:
        scan = Scan(
            workspace_id=workspace,
            repository_id=repository_id,
            commit_sha="9" * 40,
            status="succeeded",
            scanners=["sast"],
            stats={},
        )
        db.add(scan)
        db.flush()
        db.add(
            ScannerRun(
                scan_id=scan.id,
                scanner="sast",
                status="degraded",
                stats={"complete": False, "detectors": ["builtin-sast"]},
            )
        )
        verification = RemediationVerification(
            finding_id=finding_id,
            workspace_id=workspace,
            repository_id=repository_id,
            scan_id=scan.id,
            requested_by_id=user_id,
            status="pending",
        )
        db.add(verification)
        db.flush()
        complete_remediation_verifications(db, scan)
        db.commit()
        assert verification.status == "inconclusive"
        assert verification.evidence["absent"] is False
        assert db.get(Finding, finding_id).status == "open"


def test_verification_creation_is_tenant_scoped_and_queues_exact_scanner(
    client: TestClient, monkeypatch
) -> None:
    owner = register(client, email="verify-api-owner@example.com")
    workspace = workspace_id(owner)
    owner_id = client.get(f"{API}/auth/me").json()["user"]["id"]
    repository_id, finding_id = _create_finding(workspace, owner_id)
    with session_scope() as db:
        repository = db.get(Repository, repository_id)
        repository.storage_path = "C:\\repozen-test-snapshot"
        repository.last_indexed_commit = "a" * 40
        db.add(
            RepositorySnapshot(
                repository_id=repository_id,
                commit_sha="a" * 40,
                status="ready",
                storage_path="C:\\repozen-test-snapshot",
            )
        )
        db.commit()
    monkeypatch.setattr("repozen.jobs.queue.dispatch_job", lambda _job_id: None)
    queued = client.post(
        f"{API}/findings/{finding_id}/remediation-verifications",
        json={"note": "Check after deployment"},
        headers=csrf_headers(client),
    )
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "pending"
    assert queued.json()["scanner"] == "sast"

    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    register(client, email="verify-api-outsider@example.com")
    denied = client.get(f"{API}/findings/{finding_id}/remediation-verifications")
    assert denied.status_code in {403, 404}


def test_revoking_one_suppression_preserves_remaining_active_expiry_and_utc_due_date(
    client: TestClient,
) -> None:
    from datetime import UTC, datetime

    reg = register(client, email="supp-multi-owner@example.com")
    workspace = workspace_id(reg)
    owner_id = client.get(f"{API}/auth/me").json()["user"]["id"]
    repository_id, finding_id = _create_finding(workspace, owner_id)
    headers = csrf_headers(client)

    later_exp = utcnow() + timedelta(days=30)
    sooner_exp = utcnow() + timedelta(days=10)
    first = client.post(
        f"{API}/findings/{finding_id}/suppressions",
        json={
            "owner_id": owner_id,
            "reason": "Longer suppression window",
            "expires_at": later_exp.isoformat() + "Z",
        },
        headers=headers,
    )
    second = client.post(
        f"{API}/findings/{finding_id}/suppressions",
        json={
            "owner_id": owner_id,
            "reason": "Shorter suppression window",
            "expires_at": sooner_exp.isoformat() + "Z",
        },
        headers=headers,
    )
    assert first.status_code == 201 and second.status_code == 201

    revoked = client.delete(
        f"{API}/findings/{finding_id}/suppressions/{second.json()['id']}",
        headers=headers,
    )
    assert revoked.status_code == 200
    with session_scope() as db:
        finding = db.get(Finding, finding_id)
        assert finding is not None
        assert finding.suppressed_until is not None
        assert abs((finding.suppressed_until - later_exp).total_seconds()) < 2

    tz_due = datetime(2027, 1, 15, 18, 0, 0, tzinfo=UTC)
    offset_due = "2027-01-15T23:30:00+05:30"
    patched = client.patch(
        f"{API}/findings/{finding_id}",
        json={"due_date": offset_due},
        headers=headers,
    )
    assert patched.status_code == 200
    with session_scope() as db:
        finding = db.get(Finding, finding_id)
        assert finding is not None
        assert finding.due_date == tz_due.replace(tzinfo=None)

    stats = client.get(
        f"{API}/workspaces/{workspace}/findings/stats",
        params={"repository_id": repository_id},
    )
    assert stats.status_code == 200
    assert stats.json()["mean_time_to_fix_hours"] is None
