"""Scan orchestration: dependency, secret and static-analysis scanners."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from repozen.config import get_settings
from repozen.constants import ScannerStatus, ScanStatus
from repozen.db import utcnow
from repozen.errors import ApiError
from repozen.jobs.context import JobCancelled, JobContext
from repozen.logging_setup import get_logger
from repozen.models import (
    Dependency,
    FileRecord,
    Finding,
    Repository,
    RepositorySnapshot,
    Scan,
    ScannerRun,
)
from repozen.scanners.base import RawFinding
from repozen.scanners.normalizer import ingest_findings, mark_unseen_fixed
from repozen.scanners.osv import (
    advisory_references,
    advisory_severity,
    affected_versions,
    check_outdated,
    resolve_vulnerabilities,
    safe_description,
    short_advisory_ids,
)
from repozen.scanners.sast import scan_sast
from repozen.scanners.secrets import scan_secrets
from repozen.security import safe_exception_message
from repozen.services.notifications import notify_workspace
from repozen.services.remediation import complete_remediation_verifications
from repozen.services.security_policy import evaluate_scan_policy

logger = get_logger("repozen.scan")

SCANNER_ORDER = ("dependency", "secret", "sast")
CATEGORY_BY_SCANNER = {"dependency": "dependency", "secret": "secret", "sast": "sast"}


@dataclass
class ScannerOutput:
    findings: list[RawFinding] = field(default_factory=list)
    status: str = ScannerStatus.SUCCEEDED.value
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    complete: bool = True
    scanners: set[str] = field(default_factory=set)


def _run_dependency_scanner(
    db: Session,
    snapshot: RepositorySnapshot,
    repository: Repository,
    ctx: JobContext,
) -> ScannerOutput:
    settings = get_settings()
    dependencies = db.scalars(
        select(Dependency).where(Dependency.snapshot_id == snapshot.id)
    ).all()
    output = ScannerOutput(stats={"packages": len(dependencies)})
    if not dependencies:
        output.stats["vulnerable_packages"] = 0
        output.scanners = {"osv"}
        return output
    if not settings.osv_enabled:
        output.status = ScannerStatus.SKIPPED.value
        output.complete = False
        output.warnings.append("OSV dependency scanning is disabled by configuration")
        return output

    ctx.update(35, "Querying OSV for dependency advisories")
    resolution = resolve_vulnerabilities(db, list(dependencies))
    output.warnings.extend(resolution.warnings)
    output.stats.update(
        {
            "packages_checked": resolution.packages_checked,
            "cache_hits": resolution.cache_hits,
            "vulnerable_packages": len(resolution.vulns_by_package),
        }
    )
    if not resolution.complete:
        output.status = ScannerStatus.DEGRADED.value
        output.complete = False

    dependencies_by_key: dict[tuple[str, str, str], list[Dependency]] = {}
    for dep in dependencies:
        if dep.version:
            dependencies_by_key.setdefault((dep.ecosystem, dep.name, dep.version), []).append(dep)

    ctx.update(45, "Checking for outdated direct dependencies")
    outdated = check_outdated(db, list(dependencies))
    output.warnings.extend(outdated.warnings[:10])
    output.stats.update(
        {
            "outdated_checked": outdated.checked,
            "outdated": outdated.outdated,
            "outdated_unknown": outdated.unknown,
        }
    )

    for key, vulns in resolution.vulns_by_package.items():
        deps = dependencies_by_key.get(key) or []
        if not deps:
            continue
        for vuln in vulns:
            severity, confidence = advisory_severity(vuln)
            fixed_versions, listed = affected_versions(vuln, key[0], key[1])
            fixed_version = fixed_versions[0] if fixed_versions else None
            advisory_ids = short_advisory_ids(vuln)
            summary = str(vuln.get("summary") or vuln.get("id") or "Known vulnerability").strip()
            for dep in deps[:5]:
                chain = []
                if isinstance(dep.metadata_json, dict):
                    raw_chain = dep.metadata_json.get("chain") or []
                    if isinstance(raw_chain, list):
                        chain = [str(item)[:200] for item in raw_chain[:20]]
                remediation = (
                    f"Upgrade {dep.name} to {fixed_version} or later."
                    if fixed_version
                    else f"No fixed version is published for {dep.name} yet; "
                    "apply vendor mitigations, remove the dependency, or isolate its use."
                )
                output.findings.append(
                    RawFinding(
                        category="dependency",
                        scanner="osv",
                        rule_id=advisory_ids[0] if advisory_ids else "osv-advisory",
                        title=f"{dep.name} {dep.version}: {summary}"[:500],
                        severity=severity,
                        confidence=confidence,
                        description=safe_description(vuln)
                        or f"A known vulnerability affects {dep.name} {dep.version}.",
                        remediation=remediation,
                        path=dep.manifest_path,
                        manifest_path=dep.manifest_path,
                        package_name=dep.name,
                        package_version=dep.version,
                        package_ecosystem=dep.ecosystem,
                        references=advisory_references(vuln),
                        fix_available=bool(fixed_version),
                        fixed_version=fixed_version,
                        fingerprint_key=(
                            f"{dep.ecosystem}:{dep.name}@{dep.version}:"
                            f"{advisory_ids[0] if advisory_ids else summary}"
                        ),
                        metadata={
                            "direct": dep.direct,
                            "chain": chain,
                            "depth": dep.depth,
                            "scope": dep.scope,
                            "advisory_ids": advisory_ids,
                            "listed_affected_versions": listed,
                            "latest_version": (dep.metadata_json or {}).get("latest_version")
                            if isinstance(dep.metadata_json, dict)
                            else None,
                        },
                    )
                )
    output.stats["findings"] = len(output.findings)
    output.scanners = {"osv"}
    return output


def _file_rows(db: Session, snapshot_id: str) -> list[tuple[str, int, str]]:
    rows = db.execute(
        select(FileRecord.path, FileRecord.size_bytes, FileRecord.language).where(
            FileRecord.snapshot_id == snapshot_id
        )
    ).all()
    return [(path, size or 0, language or "Unknown") for path, size, language in rows]


def _run_secret_scanner(
    db: Session, snapshot: RepositorySnapshot, root: Path, ctx: JobContext
) -> ScannerOutput:
    ctx.update(58, "Scanning for committed secrets")
    rows = _file_rows(db, snapshot.id)
    result = scan_secrets(root, [(path, size) for path, size, _language in rows])
    output = ScannerOutput(
        findings=result.findings,
        status=result.status,
        warnings=result.warnings,
        stats={
            "files_scanned": result.files_scanned,
            "findings": len(result.findings),
            "tool": result.tool,
            "version": result.version,
        },
        complete=(
            result.status in {"succeeded", "degraded"}
            and not any("truncated" in warning.casefold() for warning in result.warnings)
        ),
        scanners={f"{result.tool}-secrets"} if result.tool == "builtin" else {result.tool},
    )
    return output


def _run_sast_scanner(
    db: Session, snapshot: RepositorySnapshot, root: Path, ctx: JobContext
) -> ScannerOutput:
    ctx.update(68, "Running static analysis")
    rows = _file_rows(db, snapshot.id)
    candidates = [
        (path, size, language)
        for path, size, language in rows
        if size <= 1_000_000 and language not in {"JSON", "YAML", "TOML", "Markdown", "Text"}
    ]
    result = scan_sast(root, candidates)
    output = ScannerOutput(
        findings=result.findings,
        status=result.status,
        warnings=result.warnings,
        stats={
            "files_scanned": result.files_scanned,
            "findings": len(result.findings),
            "tool": result.tool,
            "version": result.version,
        },
        complete=(
            result.status in {"succeeded", "degraded"}
            and not any("truncated" in warning.casefold() for warning in result.warnings)
        ),
        scanners={f"{result.tool}-sast"} if result.tool == "builtin" else {result.tool},
    )
    return output


def _snapshot_for_scan(
    db: Session, scan: Scan, repository: Repository
) -> RepositorySnapshot:
    snapshot = None
    if scan.commit_sha:
        if scan.trigger != "pull_request":
            snapshot = db.scalar(
                select(RepositorySnapshot)
                .where(
                    RepositorySnapshot.repository_id == repository.id,
                    RepositorySnapshot.commit_sha == scan.commit_sha,
                    RepositorySnapshot.context == "default",
                    RepositorySnapshot.status == "ready",
                )
                .order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc())
                .limit(1)
            )
        if snapshot is None:
            snapshot = db.scalar(
                select(RepositorySnapshot)
                .where(
                    RepositorySnapshot.repository_id == repository.id,
                    RepositorySnapshot.commit_sha == scan.commit_sha,
                    RepositorySnapshot.status == "ready",
                )
                .order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc())
                .limit(1)
            )
    if snapshot is None:
        snapshot = db.scalar(
            select(RepositorySnapshot)
            .where(
                RepositorySnapshot.repository_id == repository.id,
                RepositorySnapshot.context == "default",
                RepositorySnapshot.status == "ready",
            )
            .order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc())
            .limit(1)
        )
    if snapshot is None:
        raise ApiError(409, "not_indexed", "Index the repository before running a scan")
    return snapshot


def _new_finding_stats(db: Session, scan: Scan) -> tuple[int, dict[str, int]]:
    rows = db.execute(
        select(Finding.severity, func.count())
        .where(Finding.first_seen_scan_id == scan.id)
        .group_by(Finding.severity)
    ).all()
    by_severity = {str(severity): count for severity, count in rows}
    return sum(by_severity.values()), by_severity


def _notify_new_findings(
    db: Session, scan: Scan, repository: Repository, new_count: int, by_severity: dict[str, int]
) -> None:
    if new_count <= 0:
        return
    critical = by_severity.get("critical", 0)
    high = by_severity.get("high", 0)
    if critical:
        level = "critical"
        subject = f"{critical} new critical finding{'s' if critical != 1 else ''}"
    elif high:
        level = "high"
        subject = f"{high} new high-severity finding{'s' if high != 1 else ''}"
    elif by_severity.get("medium"):
        level = "medium"
        subject = f"{by_severity['medium']} new medium-severity findings"
    else:
        return
    notify_workspace(
        db,
        workspace_id=repository.workspace_id,
        notification_type="new_findings",
        title=f"{subject} in {repository.full_name}",
        body=f"Scan {scan.id[:8]} completed. Review the findings and assign remediation owners.",
        level=level,
        link=f"/repositories/{repository.id}?tab=findings",
        dedupe_key=f"scan:{scan.id}",
        exclude_user_id=scan.created_by_id,
    )


def run_scan(db: Session, scan_id: str, ctx: JobContext | None = None) -> dict:
    ctx = ctx or JobContext(db, None)
    scan = db.get(Scan, scan_id)
    if not scan:
        raise ApiError(404, "not_found", "Scan not found")
    if scan.status in {"succeeded", "failed", "cancelled"}:
        return {"scan_id": scan.id, "status": scan.status, "skipped": True}
    repository = db.get(Repository, scan.repository_id)
    if not repository:
        raise ApiError(404, "not_found", "Repository not found")
    snapshot = _snapshot_for_scan(db, scan, repository)
    root = Path(snapshot.storage_path or repository.storage_path or "")
    if not root or not root.is_dir():
        raise ApiError(410, "snapshot_missing", "The indexed repository snapshot is unavailable")

    selected = [name for name in (scan.scanners or list(SCANNER_ORDER)) if name in SCANNER_ORDER]
    selected = selected or list(SCANNER_ORDER)
    scan.scanners = selected
    scan.status = ScanStatus.RUNNING.value
    scan.started_at = utcnow()
    scan.commit_sha = snapshot.commit_sha
    scan.error = None

    runs: dict[str, ScannerRun] = {}
    for name in selected:
        run = ScannerRun(
            scan_id=scan.id,
            scanner=name,
            status=ScannerStatus.SUCCEEDED.value,
            started_at=utcnow(),
        )
        db.add(run)
        runs[name] = run
    db.commit()

    stats: dict[str, Any] = {"snapshot_id": snapshot.id, "scanners": {}}
    completed_categories: set[str] = set()
    allowed_scanners: set[str] = set()
    failed = 0
    total_new = 0
    by_severity: dict[str, int] = {}
    try:
        for index, name in enumerate(selected):
            run = runs[name]
            ctx.update(20 + index * 20, f"Running {name} scanner")
            try:
                if name == "dependency":
                    output = _run_dependency_scanner(db, snapshot, repository, ctx)
                elif name == "secret":
                    output = _run_secret_scanner(db, snapshot, root, ctx)
                else:
                    output = _run_sast_scanner(db, snapshot, root, ctx)
                run.status = output.status
                run.warnings = output.warnings[:50]
                run.stats = {
                    **output.stats,
                    "detectors": sorted(output.scanners),
                    "complete": output.complete,
                }
                run.finished_at = utcnow()
                db.flush()
                ingest = ingest_findings(
                    db,
                    scan=scan,
                    repository=repository,
                    run=run,
                    findings=output.findings,
                )
                stats["scanners"][name] = {
                    **output.stats,
                    "status": output.status,
                    "new": ingest.new,
                    "reopened": ingest.reopened,
                    "seen": ingest.seen,
                    "warnings": output.warnings[:10],
                }
                if output.status in {"succeeded", "degraded"} and output.complete:
                    completed_categories.add(CATEGORY_BY_SCANNER[name])
                    allowed_scanners.update(output.scanners)
                if output.status == "failed":
                    failed += 1
                db.commit()
            except JobCancelled:
                raise
            except Exception as exc:
                db.rollback()
                failed_run = db.get(ScannerRun, run.id)
                message = safe_exception_message(exc)
                if failed_run:
                    failed_run.status = ScannerStatus.FAILED.value
                    failed_run.error = message[:2000]
                    failed_run.finished_at = utcnow()
                failed += 1
                stats["scanners"][name] = {"status": "failed", "error": message[:300]}
                logger.exception("scanner %s failed for scan %s", name, scan.id)
                db.commit()

        ctx.update(88, "Reconciling finding lifecycle")
        fixed_count = 0
        is_pr_scan = scan.trigger == "pull_request" or snapshot.context == "pull_request"
        if completed_categories and not is_pr_scan:
            fixed_count = mark_unseen_fixed(
                db,
                scan=scan,
                repository=repository,
                categories=completed_categories,
                scanners=allowed_scanners or None,
            )
        db.commit()

        new_count, by_severity = _new_finding_stats(db, scan)
        total_new = new_count
        stats["new_findings"] = new_count
        stats["by_severity"] = by_severity
        stats["fixed_findings"] = fixed_count
        reloaded_scan = db.get(Scan, scan.id)
        assert reloaded_scan is not None
        scan = reloaded_scan
        scan.stats = stats
        scan_failed = failed and failed >= len(selected)
        scan.status = (
            ScanStatus.FAILED.value if scan_failed else ScanStatus.SUCCEEDED.value
        )
        scan.finished_at = utcnow()
        if failed:
            scan.error = f"{failed} of {len(selected)} scanners could not complete"
        if not is_pr_scan:
            repository.last_scanned_at = utcnow()
        scan.stats["security_policy"] = evaluate_scan_policy(db, scan)
        complete_remediation_verifications(db, scan)
        db.commit()
        _notify_new_findings(db, scan, repository, total_new, by_severity)
        db.commit()
        ctx.update(100, "Scan complete")
        return {
            "scan_id": scan.id,
            "status": scan.status,
            "new_findings": total_new,
            "by_severity": by_severity,
            "scanners": stats["scanners"],
        }
    except JobCancelled:
        db.rollback()
        cancelled_scan = db.get(Scan, scan_id)
        if cancelled_scan:
            cancelled_scan.status = ScanStatus.CANCELLED.value
            cancelled_scan.finished_at = utcnow()
            cancelled_scan.error = "Scan cancelled"
            for run in db.scalars(
                select(ScannerRun).where(
                    ScannerRun.scan_id == cancelled_scan.id,
                    ScannerRun.finished_at.is_(None),
                )
            ).all():
                run.status = ScannerStatus.SKIPPED.value
                run.finished_at = utcnow()
        db.commit()
        raise
    except Exception as exc:
        db.rollback()
        scan = db.get(Scan, scan_id)
        if scan:
            scan.status = ScanStatus.FAILED.value
            scan.finished_at = utcnow()
            scan.error = safe_exception_message(exc)[:2000]
            scan.stats = stats
            for run in db.scalars(
                select(ScannerRun).where(
                    ScannerRun.scan_id == scan.id, ScannerRun.finished_at.is_(None)
                )
            ).all():
                run.status = ScannerStatus.FAILED.value
                run.error = "Scan aborted"
                run.finished_at = utcnow()
        db.commit()
        logger.exception("scan %s failed", scan_id)
        raise
