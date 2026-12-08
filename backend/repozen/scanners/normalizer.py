"""Finding normalisation, deduplication and lifecycle management."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.constants import ACTIVE_FINDING_STATUSES, FindingStatus
from repozen.db import utcnow
from repozen.models import (
    Finding,
    FindingOccurrence,
    FindingStateHistory,
    Repository,
    Scan,
    ScannerRun,
)
from repozen.scanners.base import RawFinding, compute_priority, normalize_snippet


@dataclass
class IngestStats:
    new: int = 0
    reopened: int = 0
    seen: int = 0
    by_severity: dict[str, int] = field(default_factory=dict)
    finding_ids: list[str] = field(default_factory=list)


def _history(
    db: Session,
    finding: Finding,
    from_status: str | None,
    to_status: str,
    reason: str,
    actor_label: str = "system",
) -> None:
    db.add(
        FindingStateHistory(
            finding_id=finding.id,
            from_status=from_status,
            to_status=to_status,
            actor_label=actor_label,
            reason=reason,
        )
    )


def ingest_findings(
    db: Session,
    *,
    scan: Scan,
    repository: Repository,
    run: ScannerRun,
    findings: list[RawFinding],
) -> IngestStats:
    stats = IngestStats()
    batch_seen: set[str] = set()
    for raw in findings[:5000]:
        fingerprint = raw.fingerprint()
        if fingerprint in batch_seen:
            continue
        batch_seen.add(fingerprint)
        snippet = normalize_snippet(raw.snippet)
        evidence = {
            "path": raw.path,
            "start_line": raw.start_line,
            "end_line": raw.end_line,
            "snippet": snippet,
            "package": raw.package_name,
            "version": raw.package_version,
            "ecosystem": raw.package_ecosystem,
            "manifest_path": raw.manifest_path or raw.path,
            **raw.metadata,
        }
        finding = db.scalar(
            select(Finding).where(
                Finding.repository_id == repository.id, Finding.fingerprint == fingerprint
            )
        )
        if finding is None:
            priority, factors = compute_priority(
                severity=raw.severity,
                confidence=raw.confidence,
                category=raw.category,
                direct=raw.metadata.get("direct"),
                fix_available=raw.fix_available,
                chain_length=len(raw.metadata.get("chain") or []),
            )
            finding = Finding(
                workspace_id=repository.workspace_id,
                repository_id=repository.id,
                fingerprint=fingerprint,
                category=raw.category,
                scanner=raw.scanner,
                rule_id=raw.rule_id[:200],
                title=raw.title[:500],
                description=raw.description[:8000],
                remediation=raw.remediation[:8000],
                severity=raw.severity,
                source_severity=raw.severity,
                confidence=raw.confidence,
                priority_score=priority,
                priority_factors=factors,
                status=FindingStatus.OPEN.value,
                evidence=evidence,
                references=raw.references[:20],
                fix_available=raw.fix_available,
                fixed_version=raw.fixed_version,
                package_name=raw.package_name,
                package_version=raw.package_version,
                package_ecosystem=raw.package_ecosystem,
                manifest_path=raw.manifest_path or raw.path,
                first_seen_scan_id=scan.id,
                last_seen_scan_id=scan.id,
                occurrence_count=1,
            )
            db.add(finding)
            db.flush()
            _history(db, finding, None, FindingStatus.OPEN.value, f"Detected by {raw.scanner}")
            stats.new += 1
        else:
            previous_status = finding.status
            priority, factors = compute_priority(
                severity=raw.severity,
                confidence=raw.confidence,
                category=raw.category,
                direct=raw.metadata.get("direct"),
                fix_available=raw.fix_available,
                chain_length=len(raw.metadata.get("chain") or []),
            )
            finding.title = raw.title[:500]
            finding.description = raw.description[:8000]
            finding.remediation = raw.remediation[:8000]
            finding.severity = raw.severity
            finding.source_severity = raw.severity
            finding.confidence = raw.confidence
            finding.priority_score = priority
            finding.priority_factors = factors
            finding.evidence = evidence
            finding.references = raw.references[:20]
            finding.fix_available = raw.fix_available
            finding.fixed_version = raw.fixed_version
            finding.package_name = raw.package_name
            finding.package_version = raw.package_version
            finding.package_ecosystem = raw.package_ecosystem
            finding.manifest_path = raw.manifest_path or raw.path
            finding.last_seen_scan_id = scan.id
            finding.occurrence_count = (finding.occurrence_count or 0) + 1
            if previous_status == FindingStatus.FIXED.value:
                finding.status = FindingStatus.REOPENED.value
                _history(
                    db,
                    finding,
                    previous_status,
                    FindingStatus.REOPENED.value,
                    f"Reappeared in scan {scan.id[:8]}",
                )
                stats.reopened += 1
            stats.seen += 1
        existing_occurrence = db.scalar(
            select(FindingOccurrence).where(
                FindingOccurrence.finding_id == finding.id,
                FindingOccurrence.scan_id == scan.id,
            )
        )
        if existing_occurrence is None:
            db.add(
                FindingOccurrence(
                    finding_id=finding.id,
                    scan_id=scan.id,
                    scanner_run_id=run.id,
                    commit_sha=scan.commit_sha,
                    path=raw.path,
                    start_line=raw.start_line,
                    end_line=raw.end_line,
                    evidence=evidence,
                )
            )
        stats.by_severity[raw.severity] = stats.by_severity.get(raw.severity, 0) + 1
        stats.finding_ids.append(finding.id)
    return stats


def mark_unseen_fixed(
    db: Session,
    *,
    scan: Scan,
    repository: Repository,
    categories: set[str],
    scanners: set[str] | None = None,
) -> int:
    if not categories:
        return 0
    statement = select(Finding).where(
        Finding.repository_id == repository.id,
        Finding.category.in_(categories),
        Finding.status.in_(sorted(ACTIVE_FINDING_STATUSES)),
        Finding.last_seen_scan_id != scan.id,
    )
    if scanners:
        statement = statement.where(Finding.scanner.in_(sorted(scanners)))
    findings = db.scalars(statement).all()
    for finding in findings:
        previous = finding.status
        finding.status = FindingStatus.FIXED.value
        _history(
            db,
            finding,
            previous,
            FindingStatus.FIXED.value,
            f"Not detected in scan {scan.id[:8]}",
        )
    return len(findings)


def finding_is_active(finding: Finding) -> bool:
    return finding.status in ACTIVE_FINDING_STATUSES


def apply_manual_status(
    db: Session, finding: Finding, status: str, *, actor_label: str, reason: str = ""
) -> None:
    previous = finding.status
    if previous == status:
        return
    finding.status = status
    _history(db, finding, previous, status, reason or "Manual update", actor_label=actor_label)
    finding.updated_at = utcnow()
