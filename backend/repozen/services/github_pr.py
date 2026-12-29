"""Commit-specific pull request scan summaries and changed-line annotations."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.errors import ApiError
from repozen.models import Finding, FindingOccurrence, Repository, Scan
from repozen.security import redact_text


def build_pull_request_report(
    db: Session,
    *,
    repository: Repository,
    scan_id: str,
    base_sha: str,
    changed_lines: dict[str, set[int]],
    diff_complete: bool,
) -> dict[str, Any]:
    head_scan = db.get(Scan, scan_id)
    if (
        head_scan is None
        or head_scan.repository_id != repository.id
        or head_scan.status != "succeeded"
    ):
        raise ApiError(409, "pr_scan_unavailable", "The pull request scan did not succeed")

    base_scan = None
    if base_sha:
        base_scan = db.scalar(
            select(Scan)
            .where(
                Scan.repository_id == repository.id,
                Scan.commit_sha == base_sha,
                Scan.status == "succeeded",
                Scan.id != head_scan.id,
            )
            .order_by(Scan.finished_at.desc(), Scan.created_at.desc())
            .limit(1)
        )

    head_rows = db.execute(
        select(FindingOccurrence, Finding)
        .join(Finding, Finding.id == FindingOccurrence.finding_id)
        .where(FindingOccurrence.scan_id == head_scan.id)
    ).all()
    base_rows = (
        db.execute(
            select(FindingOccurrence, Finding)
            .join(Finding, Finding.id == FindingOccurrence.finding_id)
            .where(FindingOccurrence.scan_id == base_scan.id)
        ).all()
        if base_scan
        else []
    )
    head_findings = {finding.id: (occurrence, finding) for occurrence, finding in head_rows}
    base_findings = {finding.id: finding for _occurrence, finding in base_rows}
    introduced_ids = sorted(head_findings.keys() - base_findings.keys())
    resolved_ids = sorted(base_findings.keys() - head_findings.keys())

    def item(finding: Finding) -> dict[str, Any]:
        return {
            "id": finding.id,
            "title": redact_text(finding.title, max_length=500),
            "severity": finding.severity,
            "category": finding.category,
        }

    annotations: list[dict[str, Any]] = []
    for finding_id in introduced_ids:
        occurrence, finding = head_findings[finding_id]
        path = occurrence.path
        line_numbers = changed_lines.get(path or "", set())
        start = occurrence.start_line
        end = occurrence.end_line or start
        if not path or not start or not line_numbers:
            continue
        changed_line = next((line for line in sorted(line_numbers) if start <= line <= end), None)
        if changed_line is None:
            continue
        severity = str(finding.severity).lower()
        level = "failure" if severity in {"critical", "high"} else (
            "warning" if severity == "medium" else "notice"
        )
        annotations.append(
            {
                "path": path,
                "start_line": changed_line,
                "end_line": changed_line,
                "annotation_level": level,
                "title": redact_text(finding.title, max_length=200),
                "message": redact_text(
                    f"{severity.upper()} finding {finding.id[:8]}: {finding.title}",
                    max_length=1000,
                ),
            }
        )
        if len(annotations) == 50:
            break

    return {
        "head_scan_id": head_scan.id,
        "head_sha": head_scan.commit_sha,
        "base_scan_id": base_scan.id if base_scan else None,
        "base_sha": base_scan.commit_sha if base_scan else base_sha or None,
        "comparison_complete": base_scan is not None,
        "diff_complete": diff_complete,
        "introduced": [item(head_findings[finding_id][1]) for finding_id in introduced_ids],
        "resolved": [item(base_findings[finding_id]) for finding_id in resolved_ids],
        "summary": {
            "introduced": len(introduced_ids),
            "resolved": len(resolved_ids),
            "changed_line_annotations": len(annotations),
        },
        "annotations": annotations,
    }
