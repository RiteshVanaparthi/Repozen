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
