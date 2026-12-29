"""Workspace security policy evaluation for completed repository scans."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.constants import SEVERITY_RANK
from repozen.models import (
    Dependency,
    Finding,
    FindingOccurrence,
    RepositorySnapshot,
    Scan,
    ScannerRun,
    Workspace,
)


def evaluate_scan_policy(db: Session, scan: Scan) -> dict[str, Any]:
    workspace = db.get(Workspace, scan.workspace_id)
    policy = ((workspace.settings if workspace else {}) or {}).get("security_policy") or {}
    violations: list[dict[str, Any]] = []

    if scan.status != "succeeded":
        violations.append({"type": "scan_execution", "status": scan.status})

    threshold = policy.get("severity_threshold")
    threshold_rank = SEVERITY_RANK.get(threshold) if isinstance(threshold, str) else None
    if threshold_rank:
        scanned_findings = db.scalars(
            select(Finding)
            .join(FindingOccurrence, FindingOccurrence.finding_id == Finding.id)
            .where(FindingOccurrence.scan_id == scan.id)
        ).all()
        for finding in scanned_findings:
            if SEVERITY_RANK.get(finding.severity, 0) >= threshold_rank:
                violations.append(
                    {
                        "type": "severity",
                        "finding_id": finding.id,
                        "severity": finding.severity,
                        "threshold": threshold,
                    }
                )

    blocked = {str(item).casefold() for item in policy.get("blocked_licenses", [])}
    require_license = bool(policy.get("unknown_license_is_violation", False))
    snapshot = db.scalar(
        select(RepositorySnapshot)
        .where(
            RepositorySnapshot.repository_id == scan.repository_id,
            RepositorySnapshot.commit_sha == scan.commit_sha,
            RepositorySnapshot.status == "ready",
        )
        .order_by(RepositorySnapshot.created_at.desc())
    )
    if snapshot and (blocked or require_license):
        dependencies = db.scalars(
            select(Dependency).where(Dependency.snapshot_id == snapshot.id)
        ).all()
        for dependency in dependencies:
            metadata = dependency.metadata_json or {}
            raw_licenses = metadata.get("license") or metadata.get("licenses")
            licenses: list[str] = []
            if isinstance(raw_licenses, str):
                licenses.append(raw_licenses)
            elif isinstance(raw_licenses, dict):
                license_id = raw_licenses.get("type") or raw_licenses.get("name")
                if isinstance(license_id, str):
                    licenses.append(license_id)
            elif isinstance(raw_licenses, list):
                for item in raw_licenses:
                    if isinstance(item, dict):
                        license_id = item.get("type") or item.get("name")
                        if isinstance(license_id, str):
                            licenses.append(license_id)
                    elif isinstance(item, str):
                        licenses.append(item)
            license_ids = [item.strip() for item in licenses if item.strip()]
            if not license_ids and require_license:
                violations.append(
                    {
                        "type": "license_unknown",
                        "package": dependency.name,
                        "manifest_path": dependency.manifest_path,
                    }
                )
            for license_expression in license_ids:
                tokens = {
                    token.casefold()
                    for token in re.findall(r"[A-Za-z0-9.+-]+", license_expression)
                }
                disallowed = sorted(tokens & blocked)
                if disallowed:
                    violations.append(
                        {
                            "type": "license",
                            "package": dependency.name,
                            "license": license_expression,
                            "blocked_ids": disallowed,
                            "manifest_path": dependency.manifest_path,
                        }
                    )
    elif blocked or require_license:
        violations.append({"type": "license_inventory_unavailable"})

    scanner_runs = {
        run.scanner: run
        for run in db.scalars(select(ScannerRun).where(ScannerRun.scan_id == scan.id)).all()
    }
    required = policy.get("required_scanners") or []
    coverage = {
        name: scanner_runs[name].status if name in scanner_runs else "not_run"
        for name in required
    }
    for scanner, scanner_status in coverage.items():
        run = scanner_runs.get(scanner)
        complete = bool(
            run
            and run.status in {"succeeded", "degraded"}
            and (run.stats or {}).get(
                "complete", run.status == "succeeded"
            )
        )
        if not complete:
            violations.append(
                {
                    "type": "scan_coverage",
                    "scanner": scanner,
                    "status": scanner_status,
                }
            )
    return {
        "status": "fail" if violations else "pass",
        "violations": violations,
        "coverage": coverage,
    }
