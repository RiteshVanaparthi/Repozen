"""Finding exports and reports."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, enforce_rate_limit, get_auth_context
from repozen.api.findings import _finding_filters
from repozen.db import get_db
from repozen.errors import bad_request
from repozen.models import Finding, Repository
from repozen.schemas import ExportRequest, ReportRequest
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


def _render(
    fmt: str,
    *,
    findings: list[Finding],
    names: dict[str, str],
    workspace_id: str,
    user_label: str,
    repository_name: str | None,
    filters: dict,
) -> tuple[bytes, str, str]:
    if fmt not in MEDIA_TYPES:
        raise bad_request("Unsupported export format")
    rows = finding_rows(findings, names)
    title = f"Repozen findings report{f' - {repository_name}' if repository_name else ''}"
    if fmt == "csv":
        content = render_csv(rows)
    elif fmt == "json":
        content = render_json(
            rows,
            workspace_id=workspace_id,
            generated_by=user_label,
            filters=filters,
        )
    elif fmt == "sarif":
        content = render_sarif(rows)
    elif fmt == "html":
        content = render_html(
            rows, title=title, workspace_id=workspace_id, generated_by=user_label
        )
    else:
        content = render_pdf(
            rows, title=title, workspace_id=workspace_id, generated_by=user_label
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
    content, media_type, filename = _render(
        payload.format,
        findings=findings,
        names=names,
        workspace_id=workspace_id,
        user_label=context.user.name or context.user.email,
        repository_name=repository_name,
        filters={"repository_id": payload.repository_id},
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
