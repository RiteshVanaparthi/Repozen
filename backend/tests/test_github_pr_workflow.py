from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from httpx import Response

from repozen.db import session_scope
from repozen.integrations import github
from repozen.models import (
    Finding,
    FindingOccurrence,
    Repository,
    Scan,
    Workspace,
)
from repozen.services.github_pr import build_pull_request_report


def test_parse_added_line_numbers_handles_replacements_and_multiple_hunks() -> None:
    patch = (
        "@@ -1,3 +1,4 @@\n"
        " context\n"
        "-old line\n"
        "+new line\n"
        "+second new line\n"
        " context\n"
        "@@ -10,2 +11,3 @@\n"
        "+another addition\n"
        " context\n"
        "+final addition\n"
    )

    assert github.parse_added_line_numbers(patch) == {2, 3, 11, 13}


def test_pull_request_changed_lines_reports_missing_patch_as_incomplete(monkeypatch) -> None:
    class FakeClient:
        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def get(self, _url: str, **_kwargs: Any) -> Response:
            return Response(
                200,
                json=[
                    {
                        "filename": "src/auth.py",
                        "patch": "@@ -5,1 +5,2 @@\n old\n+new\n",
                    },
                    {"filename": "assets/archive.bin"},
                ],
            )

    monkeypatch.setattr(github, "_client", lambda: FakeClient())
    changed, complete = github.pull_request_changed_lines(
        "acme/demo-service", 42, "test-github-token"
    )

    assert changed == {"src/auth.py": {6}}
    assert complete is False


def test_create_pull_request_check_sanitizes_annotations(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    class FakeClient:
        def __enter__(self) -> FakeClient:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def post(self, _url: str, **kwargs: Any) -> Response:
            captured.update(kwargs)
            return Response(201, json={"id": 123, "html_url": "https://github.test/check/123"})

    monkeypatch.setattr(github, "_client", lambda: FakeClient())
    result = github.create_pull_request_check(
        "acme/demo-service",
        "a" * 40,
        title="Repozen scan",
        summary="No secrets in this summary",
        conclusion="success",
        annotations=[
            {
                "path": "src/auth.py",
                "start_line": 6,
                "end_line": 6,
                "annotation_level": "warning",
                "message": "Review this finding",
            },
            {
                "path": "../outside.py",
                "start_line": 1,
                "end_line": 1,
                "annotation_level": "failure",
                "message": "Invalid path",
            },
        ],
        token="test-github-token",  # noqa: S106 - test token
    )

    assert result["id"] == 123
    payload = captured["json"]
    assert payload["head_sha"] == "a" * 40
    assert payload["conclusion"] == "success"
    assert payload["output"]["annotations"] == [
        {
            "path": "src/auth.py",
            "start_line": 6,
            "end_line": 6,
            "annotation_level": "warning",
            "message": "Review this finding",
            "title": "Repozen finding",
        }
    ]


def test_pull_request_report_compares_commits_and_annotates_changed_lines(
    client: TestClient,
) -> None:
    with session_scope() as db:
        workspace = Workspace(name="PR report", slug="pr-report")
        db.add(workspace)
        db.flush()
        repository = Repository(
            workspace_id=workspace.id,
            provider="github",
            owner="acme",
            name="demo-service",
            full_name="acme/demo-service",
            visibility="private",
            default_branch="main",
            status="ready",
        )
        db.add(repository)
        db.flush()
        base_scan = Scan(
            workspace_id=workspace.id,
            repository_id=repository.id,
            commit_sha="c" * 40,
            status="succeeded",
            scanners=["sast"],
        )
        head_scan = Scan(
            workspace_id=workspace.id,
            repository_id=repository.id,
            commit_sha="a" * 40,
            status="succeeded",
            scanners=["sast"],
        )
        db.add_all([base_scan, head_scan])
        db.flush()
        resolved = Finding(
            workspace_id=workspace.id,
            repository_id=repository.id,
            fingerprint="b" * 64,
            category="sast",
            scanner="semgrep",
            title="Old issue",
            severity="medium",
        )
        introduced = Finding(
            workspace_id=workspace.id,
            repository_id=repository.id,
            fingerprint="a" * 64,
            category="sast",
            scanner="semgrep",
            title="New issue",
            severity="high",
        )
        db.add_all([resolved, introduced])
        db.flush()
        db.add_all(
            [
                FindingOccurrence(
                    finding_id=resolved.id,
                    scan_id=base_scan.id,
                    commit_sha=base_scan.commit_sha,
                    path="src/old.py",
                    start_line=4,
                    end_line=4,
                ),
                FindingOccurrence(
                    finding_id=introduced.id,
                    scan_id=head_scan.id,
                    commit_sha=head_scan.commit_sha,
                    path="src/auth.py",
                    start_line=10,
                    end_line=10,
                ),
            ]
        )
        db.flush()

        report = build_pull_request_report(
            db,
            repository=repository,
            scan_id=head_scan.id,
            base_sha=base_scan.commit_sha,
            changed_lines={"src/auth.py": {10}},
            diff_complete=True,
        )

    assert report["comparison_complete"] is True
    assert report["summary"] == {
        "introduced": 1,
        "resolved": 1,
        "changed_line_annotations": 1,
    }
    assert report["annotations"][0]["path"] == "src/auth.py"
    assert report["annotations"][0]["start_line"] == 10
    assert report["annotations"][0]["annotation_level"] == "failure"


def test_default_job_dedupe_does_not_reuse_active_pr_job(client: TestClient) -> None:
    from repozen.jobs.queue import create_job

    with session_scope() as db:
        workspace = Workspace(name="Dedupe WS", slug="dedupe-ws")
        db.add(workspace)
        db.flush()
        repository = Repository(
            workspace_id=workspace.id,
            provider="github",
            owner="acme",
            name="dedupe-repo",
            full_name="acme/dedupe-repo",
            visibility="private",
            default_branch="main",
            status="ready",
        )
        db.add(repository)
        db.flush()

        pr_job, pr_created = create_job(
            db,
            job_type="index_repository",
            payload={"repository_id": repository.id, "trigger": "pull_request"},
            workspace_id=workspace.id,
            repository_id=repository.id,
            dedupe_key="pull_request:42:acme/dedupe-repo:" + "a" * 40,
            dedupe=True,
        )
        push_job, push_created = create_job(
            db,
            job_type="index_repository",
            payload={"repository_id": repository.id, "trigger": "push"},
            workspace_id=workspace.id,
            repository_id=repository.id,
            dedupe_key=None,
            dedupe=True,
        )
        dup_push, dup_created = create_job(
            db,
            job_type="index_repository",
            payload={"repository_id": repository.id, "trigger": "push"},
            workspace_id=workspace.id,
            repository_id=repository.id,
            dedupe_key=None,
            dedupe=True,
        )

    assert pr_created is True
    assert push_created is True
    assert push_job.id != pr_job.id
    assert dup_created is False
    assert dup_push.id == push_job.id


def test_pr_snapshot_stays_separate_from_default_repository_view(
    auth_client: tuple[TestClient, dict], tmp_path, monkeypatch
) -> None:
    from conftest import workspace_id

    from repozen.indexing.pipeline import index_repository
    from repozen.models import RepositorySnapshot
    from repozen.services.repositories import latest_snapshot

    API = "/api/v1"

    client, reg = auth_client
    ws = workspace_id(reg)
    default_sha = "1" * 40
    pr_sha = "2" * 40

    with session_scope() as db:
        repo = Repository(
            workspace_id=ws,
            provider="github",
            owner="acme",
            name="snap-iso",
            full_name="acme/snap-iso",
            visibility="public",
            default_branch="main",
            last_indexed_commit=default_sha,
            status="ready",
            settings={"ref": "main", "auto_scan": True},
        )
        db.add(repo)
        db.flush()
        default_snap = RepositorySnapshot(
            repository_id=repo.id,
            commit_sha=default_sha,
            ref="main",
            context="default",
            status="ready",
            stats={"file_count": 1},
        )
        db.add(default_snap)
        db.commit()
        repo_id = repo.id
        default_snap_id = default_snap.id

    def fake_prepare(db, repo, ctx, *, source_full_name=None, source_ref=None):
        dest = tmp_path / "pr_extracted"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "pr_only.py").write_text("def from_pr():\n    return 42\n", encoding="utf-8")
        return (
            dest,
            pr_sha,
            source_ref or pr_sha,
            {"files": 1},
            {"source_full_name": source_full_name, "source_ref": source_ref},
        )

    monkeypatch.setattr("repozen.indexing.pipeline._prepare_source", fake_prepare)
    monkeypatch.setattr("repozen.indexing.pipeline.cleanup_snapshots", lambda *a, **kw: None)

    with session_scope() as db:
        result = index_repository(
            db,
            repo_id,
            source_full_name="fork-user/snap-iso",
            source_ref=pr_sha,
            snapshot_context="pull_request",
            pr_number=77,
        )
        assert result["commit_sha"] == pr_sha

        reloaded = db.get(Repository, repo_id)
        assert reloaded is not None
        assert reloaded.last_indexed_commit == default_sha
        assert reloaded.default_branch == "main"

        default_latest = latest_snapshot(db, repo_id)
        assert default_latest is not None
        assert default_latest.id == default_snap_id
        assert default_latest.context == "default"
        assert default_latest.commit_sha == default_sha

        any_latest = latest_snapshot(db, repo_id, include_pull_requests=True)
        assert any_latest is not None
        assert any_latest.context == "pull_request"
        assert any_latest.pr_number == 77
        assert any_latest.commit_sha == pr_sha

    api_resp = client.get(f"{API}/repositories/{repo_id}")
    assert api_resp.status_code == 200
    body = api_resp.json()
    assert body["last_indexed_commit"] == default_sha
    assert body["latest_snapshot"]["context"] == "default"
    assert body["latest_snapshot"]["commit_sha"] == default_sha


def test_pr_index_failure_and_pr_scan_do_not_mutate_default_repository_state(
    auth_client: tuple[TestClient, dict], tmp_path, monkeypatch
) -> None:
    import hashlib
    import hmac
    import json

    from conftest import workspace_id

    from repozen.indexing.pipeline import index_repository
    from repozen.models import Integration, RepositorySnapshot
    from repozen.scanners.pipeline import run_scan
    from repozen.security import encrypt_secret

    _client, reg = auth_client
    ws = workspace_id(reg)
    default_sha = "3" * 40
    pr_sha = "4" * 40

    pr_dir = tmp_path / "pr_clean"
    pr_dir.mkdir(parents=True, exist_ok=True)
    (pr_dir / "clean.py").write_text("VALUE = 1\n", encoding="utf-8")

    with session_scope() as db:
        repo = Repository(
            workspace_id=ws,
            provider="github",
            owner="acme",
            name="pr-isolated",
            full_name="acme/pr-isolated",
            visibility="public",
            default_branch="main",
            last_indexed_commit=default_sha,
            status="ready",
            settings={"ref": "main", "auto_scan": True},
        )
        db.add(repo)
        db.flush()
        db.add(
            RepositorySnapshot(
                repository_id=repo.id,
                commit_sha=pr_sha,
                ref=pr_sha,
                context="pull_request",
                pr_number=88,
                storage_path=str(pr_dir),
                status="ready",
                stats={"file_count": 1},
            )
        )
        default_finding = Finding(
            workspace_id=ws,
            repository_id=repo.id,
            fingerprint="9" * 64,
            category="sast",
            scanner="builtin-sast",
            rule_id="default-rule",
            title="Existing default branch finding",
            severity="high",
            source_severity="high",
            confidence="high",
            status="open",
        )
        db.add(default_finding)
        db.flush()
        pr_scan = Scan(
            workspace_id=ws,
            repository_id=repo.id,
            commit_sha=pr_sha,
            trigger="pull_request",
            status="queued",
            scanners=["sast"],
            stats={},
        )
        db.add(pr_scan)
        db.commit()
        repo_id = repo.id
        finding_id = default_finding.id
        scan_id = pr_scan.id

    def failing_prepare(*_args, **_kwargs):
        raise RuntimeError("fork disappeared")

    monkeypatch.setattr("repozen.indexing.pipeline._prepare_source", failing_prepare)
    with session_scope() as db:
        try:
            index_repository(
                db,
                repo_id,
                source_full_name="fork-user/pr-isolated",
                source_ref=pr_sha,
                snapshot_context="pull_request",
                pr_number=88,
            )
        except RuntimeError:
            pass
        else:
            raise AssertionError("Expected failing PR index to raise")
        reloaded = db.get(Repository, repo_id)
        assert reloaded is not None
        assert reloaded.status == "ready"
        assert reloaded.error is None

    with session_scope() as db:
        result = run_scan(db, scan_id)
        assert result["status"] == "succeeded"
        assert db.get(Finding, finding_id).status == "open"
        reloaded_repo = db.get(Repository, repo_id)
        assert reloaded_repo is not None
        assert reloaded_repo.last_scanned_at is None

    secret = "whsec_test_malformed_pr"  # noqa: S105 - test webhook secret
    with session_scope() as db:
        db.add(
            Integration(
                workspace_id=ws,
                provider="github",
                kind="pat",
                status="connected",
                auto_scan=True,
                webhook_secret_encrypted=encrypt_secret(secret),
            )
        )
        db.commit()
    payload = {
        "action": "opened",
        "number": "not-an-integer",
        "repository": {"full_name": "acme/pr-isolated"},
        "pull_request": {
            "number": "not-an-integer",
            "head": {"repo": {"full_name": "fork-user/pr-isolated"}, "sha": pr_sha},
            "base": {"sha": default_sha},
        },
    }
    raw = json.dumps(payload).encode("utf-8")
    sig = "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    resp = _client.post(
        "/api/v1/webhooks/github",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "pull_request",
            "X-GitHub-Delivery": "malformed-pr-number-1",
            "X-Hub-Signature-256": sig,
        },
    )
    assert resp.status_code == 202
    assert resp.json()["ignored"] is True
    with session_scope() as db:
        reloaded_repo = db.get(Repository, repo_id)
        assert reloaded_repo is not None
        assert reloaded_repo.status == "ready"
