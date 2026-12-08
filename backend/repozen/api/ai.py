"""AI configuration and assistance routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, enforce_rate_limit, get_auth_context
from repozen.constants import Role
from repozen.db import get_db
from repozen.errors import ApiError, not_found
from repozen.models import AIRequestAudit, Finding, Repository, Scan
from repozen.schemas import (
    AIAnswerRequest,
    AIConfigUpdate,
    AIFindingRequest,
    AISummariseScanRequest,
)
from repozen.services.access import require_repository, require_workspace
from repozen.services.ai import (
    AIResult,
    AIUnavailable,
    ask_question,
    config_dict,
    config_for_workspace,
    explain_finding,
    propose_fix,
    summarise_scan,
    update_config,
)
from repozen.services.audit import record_audit

router = APIRouter(tags=["ai"])


@router.get("/workspaces/{workspace_id}/ai/config")
def get_ai_config(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id)
    config = config_for_workspace(db, workspace_id)
    return config_dict(config, access.workspace.settings or {})


@router.put("/workspaces/{workspace_id}/ai/config")
def put_ai_config(
    workspace_id: str,
    payload: AIConfigUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.ADMIN)
    config = update_config(
        db,
        workspace_id=workspace_id,
        actor_id=context.user.id,
        provider=payload.provider,
        base_url=payload.base_url,
        model=payload.model,
        api_key=payload.api_key,
        external_enabled=payload.external_enabled,
        disclosure_ack=payload.disclosure_ack,
        workspace_settings=access.workspace.settings or {},
    )
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="ai.config_updated",
        target_type="workspace",
        target_id=workspace_id,
        metadata={
            "provider": payload.provider,
            "external_enabled": payload.external_enabled,
            "model": payload.model,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    return config_dict(config, access.workspace.settings or {})


def _audit_ai(
    db: Session,
    *,
    workspace_id: str,
    user_id: str,
    repository_id: str | None,
    kind: str,
    provider: str,
    model: str | None,
    data_categories: list[str],
    prompt_chars: int,
    citation_count: int,
    success: bool,
    error_code: str | None = None,
) -> None:
    db.add(
        AIRequestAudit(
            workspace_id=workspace_id,
            user_id=user_id,
            repository_id=repository_id,
            kind=kind,
            provider=provider or "unknown",
            model=model,
            data_categories=data_categories,
            prompt_chars=prompt_chars,
            citation_count=citation_count,
            success=success,
            error_code=error_code,
        )
    )
    db.commit()


def _ai_response(result: AIResult, disclaimer: str) -> dict:
    payload: dict = {
        "answer": result.answer,
        "citations": [citation.as_dict() for citation in result.citations],
        "provider": result.provider,
        "model": result.model,
        "external": result.external,
        "context_chars": result.context_chars,
        "insufficient_evidence": result.insufficient_evidence,
        "preview_only": result.preview_only,
        "advisory": True,
        "disclaimer": disclaimer,
    }
    if result.preview_only and result.outbound_payload is not None:
        payload["outbound_payload"] = result.outbound_payload
    if result.diff is not None:
        payload["diff"] = result.diff
    if result.diff_validation is not None:
        payload["diff_validation"] = result.diff_validation
    if result.rollback_guidance is not None:
        payload["rollback_guidance"] = result.rollback_guidance
    return payload


@router.post("/workspaces/{workspace_id}/ai/ask")
@router.post("/workspaces/{workspace_id}/ai/answer")
def ask_ai(
    workspace_id: str,
    payload: AIAnswerRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id)
    repo, _repo_access = require_repository(db, context.user, payload.repository_id, Role.VIEWER)
    if repo.workspace_id != workspace_id:
        raise not_found("Repository")
    enforce_rate_limit(request, "ai-ask", limit=30, window=3600)
    config = config_for_workspace(db, workspace_id)
    try:
        result = ask_question(
            db,
            repository=repo,
            workspace_settings=access.workspace.settings or {},
            question=payload.question,
            preview_only=payload.preview_only,
        )
    except AIUnavailable as exc:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repo.id,
            kind="ask",
            provider=config.provider if config else "disabled",
            model=config.model if config else None,
            data_categories=[],
            prompt_chars=0,
            citation_count=0,
            success=False,
            error_code=exc.code,
        )
        raise
    except ApiError as exc:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repo.id,
            kind="ask",
            provider=config.provider if config else "unknown",
            model=config.model if config else None,
            data_categories=[],
            prompt_chars=0,
            citation_count=0,
            success=False,
            error_code=exc.code,
        )
        raise
    if not result.preview_only:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repo.id,
            kind="ask",
            provider=result.provider,
            model=result.model,
            data_categories=(
                ["code_excerpts", "file_paths"] if result.external else ["local_context"]
            ),
            prompt_chars=result.context_chars,
            citation_count=len(result.citations),
            success=True,
        )
    return _ai_response(
        result,
        "AI answers can be wrong. Verify suggested changes against tests and "
        "repository policy before applying them.",
    )


@router.post("/workspaces/{workspace_id}/ai/finding")
@router.post("/workspaces/{workspace_id}/ai/explain-finding")
def explain_finding_ai(
    workspace_id: str,
    payload: AIFindingRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id)
    finding = db.get(Finding, payload.finding_id)
    if not finding or finding.workspace_id != workspace_id:
        raise not_found("Finding")
    repository = db.get(Repository, finding.repository_id)
    if not repository:
        raise not_found("Finding")
    enforce_rate_limit(request, "ai-finding", limit=40, window=3600)
    config = config_for_workspace(db, workspace_id)
    try:
        result = explain_finding(
            db,
            finding=finding,
            repository=repository,
            workspace_settings=access.workspace.settings or {},
            preview_only=payload.preview_only,
        )
    except AIUnavailable as exc:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repository.id,
            kind="finding",
            provider=config.provider if config else "disabled",
            model=config.model if config else None,
            data_categories=[],
            prompt_chars=0,
            citation_count=0,
            success=False,
            error_code=exc.code,
        )
        raise
    except ApiError as exc:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repository.id,
            kind="finding",
            provider=config.provider if config else "unknown",
            model=config.model if config else None,
            data_categories=[],
            prompt_chars=0,
            citation_count=0,
            success=False,
            error_code=exc.code,
        )
        raise
    if not result.preview_only:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repository.id,
            kind="finding",
            provider=result.provider,
            model=result.model,
            data_categories=(
                ["code_excerpts", "finding_metadata"] if result.external else ["local_context"]
            ),
            prompt_chars=result.context_chars,
            citation_count=len(result.citations),
            success=True,
        )
    return _ai_response(
        result,
        "AI remediation guidance is advisory. Confirm the finding and validate "
        "any patch with tests before deployment.",
    )


@router.post("/workspaces/{workspace_id}/ai/propose-fix")
def propose_fix_ai(
    workspace_id: str,
    payload: AIFindingRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id)
    finding = db.get(Finding, payload.finding_id)
    if not finding or finding.workspace_id != workspace_id:
        raise not_found("Finding")
    repository = db.get(Repository, finding.repository_id)
    if not repository:
        raise not_found("Finding")
    enforce_rate_limit(request, "ai-propose-fix", limit=30, window=3600)
    config = config_for_workspace(db, workspace_id)
    try:
        result = propose_fix(
            db,
            finding=finding,
            repository=repository,
            workspace_settings=access.workspace.settings or {},
            preview_only=payload.preview_only,
        )
    except ApiError as exc:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repository.id,
            kind="propose_fix",
            provider=config.provider if config else "disabled",
            model=config.model if config else None,
            data_categories=[],
            prompt_chars=0,
            citation_count=0,
            success=False,
            error_code=exc.code,
        )
        raise
    if not result.preview_only:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repository.id,
            kind="propose_fix",
            provider=result.provider,
            model=result.model,
            data_categories=(
                ["code_excerpts", "finding_metadata"] if result.external else ["local_context"]
            ),
            prompt_chars=result.context_chars,
            citation_count=len(result.citations),
            success=True,
        )
    return _ai_response(
        result,
        "Proposed patches are advisory diffs only and are never applied automatically.",
    )


@router.post("/workspaces/{workspace_id}/ai/summarise-scan")
def summarise_scan_ai(
    workspace_id: str,
    payload: AISummariseScanRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id)
    scan = db.get(Scan, payload.scan_id)
    if not scan or scan.workspace_id != workspace_id:
        raise not_found("Scan")
    repository = db.get(Repository, scan.repository_id)
    if not repository:
        raise not_found("Scan")
    enforce_rate_limit(request, "ai-summarise", limit=30, window=3600)
    config = config_for_workspace(db, workspace_id)
    try:
        result = summarise_scan(
            db,
            scan=scan,
            repository=repository,
            workspace_settings=access.workspace.settings or {},
            preview_only=payload.preview_only,
        )
    except ApiError as exc:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repository.id,
            kind="summarise_scan",
            provider=config.provider if config else "disabled",
            model=config.model if config else None,
            data_categories=[],
            prompt_chars=0,
            citation_count=0,
            success=False,
            error_code=exc.code,
        )
        raise
    if not result.preview_only:
        _audit_ai(
            db,
            workspace_id=workspace_id,
            user_id=context.user.id,
            repository_id=repository.id,
            kind="summarise_scan",
            provider=result.provider,
            model=result.model,
            data_categories=(
                ["finding_metadata"] if result.external else ["local_context"]
            ),
            prompt_chars=result.context_chars,
            citation_count=len(result.citations),
            success=True,
        )
    return _ai_response(
        result,
        "AI scan summaries are advisory. Verify prioritisation against repository context.",
    )
