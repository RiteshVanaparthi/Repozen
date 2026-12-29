"""Finding exports and reports."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, enforce_rate_limit, get_auth_context
from repozen.api.findings import _finding_filters
from repozen.db import get_db
from repozen.errors import bad_request
from repozen.models import Finding, Repository, RepositorySnapshot, Scan, ScannerRun
from repozen.schemas import ExportRequest, ReportRequest
from repozen.serializers import iso
from repozen.services.access import require_repository, require_workspace
from repozen.services.audit import record_audit
from repozen.services.exports import (
    finding_rows,
    render_csv,
    render_html,
    render_json,
    render_pdf,
    render_sarif,
)

router = APIRouter(tags=["reports"])

MEDIA_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "sarif": "application/sarif+json; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "pdf": "application/pdf",
}

EXTENSIONS = {"csv": "csv", "json": "json", "sarif": "sarif", "html": "html", "pdf": "pdf"}


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-.")
    return cleaned[:80] or "repozen-findings"


def _load_findings(
    db: Session,
    *,
    workspace_id: str,
    repository_id: str | None,
    status: list[str] | None,
    severity: list[str] | None,
    category: list[str] | None,
) -> tuple[list[Finding], dict[str, str]]:
    statement = _finding_filters(
        select(Finding),
        workspace_id=workspace_id,
        repository_id=repository_id,
        status=status or [],
        severity=severity or [],
        category=category or [],
    ).order_by(Finding.priority_score.desc(), Finding.created_at.desc())
    findings = list(db.scalars(statement.limit(5000)).all())
    repository_ids = {finding.repository_id for finding in findings}
    names = {
        repo.id: repo.full_name
        for repo in db.scalars(
            select(Repository).where(Repository.id.in_(repository_ids))
        ).all()
    }
    return findings, names


def _build_provenance(
    db: Session, *, workspace_id: str, repository_id: str | None
) -> dict:
    scan_stmt = (
        select(Scan)
        .where(Scan.workspace_id == workspace_id)
        .order_by(Scan.created_at.desc())
    )
    if repository_id:
        scan_stmt = scan_stmt.where(Scan.repository_id == repository_id)
    latest_scan = db.scalar(scan_stmt.limit(1))
    latest_snap = None
    if latest_scan and latest_scan.commit_sha:
        match_stmt = (
            select(RepositorySnapshot)
            .join(Repository, Repository.id == RepositorySnapshot.repository_id)
            .where(
                Repository.workspace_id == workspace_id,
                RepositorySnapshot.commit_sha == latest_scan.commit_sha,
            )
            .order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc())
        )
        if repository_id:
            match_stmt = match_stmt.where(RepositorySnapshot.repository_id == repository_id)
        latest_snap = db.scalar(match_stmt.limit(1))
    if latest_snap is None:
        snap_stmt = (
            select(RepositorySnapshot)
            .join(Repository, Repository.id == RepositorySnapshot.repository_id)
            .where(
                Repository.workspace_id == workspace_id,
                RepositorySnapshot.context == "default",
            )
            .order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc())
        )
        if repository_id:
            snap_stmt = snap_stmt.where(RepositorySnapshot.repository_id == repository_id)
        latest_snap = db.scalar(snap_stmt.limit(1))

    tool_versions: dict[str, str] = {}
    limitations: list[str] = []
    skipped_items: dict[str, int] = {}
    scanner_runs: list[dict[str, Any]] = []
    if latest_snap and isinstance(latest_snap.stats, dict):
        tv = latest_snap.stats.get("tool_versions") or {}
        if isinstance(tv, dict):
            tool_versions.update({str(k): str(v) for k, v in tv.items()})
        sk = latest_snap.stats.get("skipped") or {}
        if isinstance(sk, dict):
            skipped_items = {str(k): int(v) for k, v in sk.items() if isinstance(v, int)}
        for w in (latest_snap.stats.get("warnings") or [])[:10]:
            limitations.append(str(w))

    enabled_scanners: list[str] = []
    if latest_scan:
        enabled_scanners = [str(s) for s in (latest_scan.scanners or [])]
        runs = db.scalars(
            select(ScannerRun).where(ScannerRun.scan_id == latest_scan.id)
        ).all()
        for run in runs:
            tool_name = str((run.stats or {}).get("tool") or run.scanner)
            tool_ver = (run.stats or {}).get("version") or run.version
            if tool_ver:
                tool_versions[tool_name] = str(tool_ver)
            for w in (run.warnings or [])[:5]:
                limitations.append(str(w))
            scanner_runs.append(
                {
                    "scanner": run.scanner,
                    "status": run.status,
                    "version": str(tool_ver) if tool_ver else None,
                    "exit_code": run.exit_code,
                    "stats": run.stats or {},
                    "warnings": [str(w) for w in (run.warnings or [])[:10]],
                    "error": str(run.error)[:500] if run.error else None,
                }
            )

    return {
        "scan_id": latest_scan.id if latest_scan else None,
        "scan_timestamp": iso(latest_scan.finished_at or latest_scan.created_at)
        if latest_scan
        else None,
        "commit_sha": (
            latest_scan.commit_sha
            if latest_scan and latest_scan.commit_sha
            else (latest_snap.commit_sha if latest_snap else None)
        ),
        "enabled_scanners": enabled_scanners,
        "tool_versions": tool_versions,
        "scanner_runs": scanner_runs,
        "coverage_complete": bool(scanner_runs)
        and latest_scan is not None
        and latest_scan.status == "succeeded"
        and all(run["status"] == "succeeded" for run in scanner_runs),
        "skipped_items": skipped_items,
        "limitations": list(dict.fromkeys(limitations))[:15],
    }


def _render(
    fmt: str,
    *,
    findings: list[Finding],
    names: dict[str, str],
    workspace_id: str,
    user_label: str,
    repository_name: str | None,
    filters: dict,
    provenance: dict,
) -> tuple[bytes, str, str]:
    if fmt not in MEDIA_TYPES:
        raise bad_request("Unsupported export format")
    rows = finding_rows(findings, names)
    title = f"Repozen findings report{f' - {repository_name}' if repository_name else ''}"
    if fmt == "csv":
        content = render_csv(rows, provenance=provenance)
    elif fmt == "json":
        content = render_json(
            rows,
            workspace_id=workspace_id,
            generated_by=user_label,
            filters=filters,
            provenance=provenance,
        )
    elif fmt == "sarif":
        content = render_sarif(rows, provenance=provenance)
    elif fmt == "html":
        content = render_html(
            rows,
            title=title,
            workspace_id=workspace_id,
            generated_by=user_label,
            provenance=provenance,
        )
    else:
        content = render_pdf(
            rows,
            title=title,
            workspace_id=workspace_id,
            generated_by=user_label,
            provenance=provenance,
        )
    base = repository_name or workspace_id
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    filename = f"{_safe_filename(base)}-findings-{stamp}.{EXTENSIONS[fmt]}"
    return content, MEDIA_TYPES[fmt], filename


@router.post("/workspaces/{workspace_id}/exports")
def export_findings(
    workspace_id: str,
    payload: ExportRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    require_workspace(db, context.user, workspace_id)
    enforce_rate_limit(request, "export", limit=20, window=3600)
    repository_name = None
    if payload.repository_id:
        repo, _access = require_repository(db, context.user, payload.repository_id)
        if repo.workspace_id != workspace_id:
            raise bad_request("The repository does not belong to this workspace")
        repository_name = repo.name
    findings, names = _load_findings(
        db,
        workspace_id=workspace_id,
        repository_id=payload.repository_id,
        status=payload.status,
        severity=payload.severity,
        category=payload.category,
    )
    provenance = _build_provenance(
        db, workspace_id=workspace_id, repository_id=payload.repository_id
    )
    content, media_type, filename = _render(
        payload.format,
        findings=findings,
        names=names,
        workspace_id=workspace_id,
        user_label=context.user.name or context.user.email,
        repository_name=repository_name,
        filters={
            "repository_id": payload.repository_id,
            "status": payload.status,
            "severity": payload.severity,
            "category": payload.category,
        },
        provenance=provenance,
    )
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="findings.exported",
        target_type="workspace",
        target_id=workspace_id,
        metadata={"format": payload.format, "count": len(findings)},
        ip_address=client_ip(request),
    )
    db.commit()
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/workspaces/{workspace_id}/reports")
def create_report(
    workspace_id: str,
    payload: ReportRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    require_workspace(db, context.user, workspace_id)
    enforce_rate_limit(request, "report", limit=10, window=3600)
    repository_name = None
    if payload.repository_id:
        repo, _access = require_repository(db, context.user, payload.repository_id)
        if repo.workspace_id != workspace_id:
            raise bad_request("The repository does not belong to this workspace")
        repository_name = repo.name
    findings, names = _load_findings(
        db,
        workspace_id=workspace_id,
        repository_id=payload.repository_id,
        status=None,
        severity=None,
        category=None,
    )
    provenance = _build_provenance(
        db, workspace_id=workspace_id, repository_id=payload.repository_id
    )
    content, media_type, filename = _render(
        payload.format,
        findings=findings,
        names=names,
        workspace_id=workspace_id,
        user_label=context.user.name or context.user.email,
        repository_name=repository_name,
        filters={"repository_id": payload.repository_id},
        provenance=provenance,
    )
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="report.generated",
        target_type="workspace",
        target_id=workspace_id,
        metadata={"format": payload.format, "count": len(findings)},
        ip_address=client_ip(request),
    )
    db.commit()
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
