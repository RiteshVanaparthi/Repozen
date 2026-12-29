"""GitHub integration management and signed webhook ingestion."""

from __future__ import annotations

import hashlib
import json
import re
import secrets

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, enforce_rate_limit, get_auth_context
from repozen.config import get_settings
from repozen.constants import Role
from repozen.db import get_db, utcnow
from repozen.errors import ApiError, bad_request, not_found
from repozen.integrations.github import (
    GitHubError,
    get_authenticated_user,
    list_repositories,
    validate_full_name,
    verify_webhook_signature,
)
from repozen.jobs.queue import enqueue_job
from repozen.models import Integration, Repository, WebhookEvent
from repozen.schemas import IntegrationConnect, IntegrationUpdate
from repozen.security import decrypt_secret, encrypt_secret, redact_text
from repozen.serializers import integration_dict
from repozen.services.access import require_workspace
from repozen.services.audit import record_audit

router = APIRouter(tags=["integrations"])
public_router = APIRouter(tags=["webhooks"])

MAX_WEBHOOK_BYTES = 5 * 1024 * 1024


def _webhook_url() -> str:
    settings = get_settings()
    return f"{settings.public_web_url.rstrip('/')}{settings.api_prefix}/webhooks/github"


async def _read_webhook_body(request: Request) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise bad_request("Invalid webhook Content-Length") from exc
        if declared_length < 0:
            raise bad_request("Invalid webhook Content-Length")
        if declared_length > MAX_WEBHOOK_BYTES:
            raise ApiError(413, "payload_too_large", "Webhook payload is too large")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_WEBHOOK_BYTES:
            raise ApiError(413, "payload_too_large", "Webhook payload is too large")
        body.extend(chunk)
    return bytes(body)


def _github_integration(db: Session, workspace_id: str) -> Integration | None:
    return db.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id, Integration.provider == "github"
        )
    )


@router.get("/workspaces/{workspace_id}/integrations")
def list_integrations(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    integration = _github_integration(db, workspace_id)
    return {"items": [integration_dict(integration)]}


@router.get("/workspaces/{workspace_id}/integrations/github")
def get_github_integration(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    return integration_dict(_github_integration(db, workspace_id))


@router.post("/workspaces/{workspace_id}/integrations/github")
def connect_github_integration(
    workspace_id: str,
    payload: IntegrationConnect,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id, Role.ADMIN)
    enforce_rate_limit(request, "integration-connect", limit=10, window=3600)
    try:
        account = get_authenticated_user(payload.token)
    except GitHubError as exc:
        raise ApiError(exc.status_code, "github_error", exc.message) from exc
    integration = _github_integration(db, workspace_id)
    generated_secret: str | None = None
    if integration is None:
        integration = Integration(workspace_id=workspace_id, provider="github")
        db.add(integration)
    integration.kind = "pat"
    integration.external_account = str(account.get("login") or "")[:200] or None
    integration.token_encrypted = encrypt_secret(payload.token)
    if payload.webhook_secret:
        integration.webhook_secret_encrypted = encrypt_secret(payload.webhook_secret)
    elif not integration.webhook_secret_encrypted:
        generated_secret = secrets.token_urlsafe(32)
        integration.webhook_secret_encrypted = encrypt_secret(generated_secret)
    integration.auto_scan = payload.auto_scan
    integration.post_pr_summary = payload.post_pr_summary
    integration.status = "connected"
    integration.scopes = ["repo"]
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="integration.github_connected",
        target_type="integration",
        target_id=integration.id,
        metadata={"account": integration.external_account},
        ip_address=client_ip(request),
    )
    db.commit()
    data = integration_dict(integration)
    data["webhook_url"] = _webhook_url()
    if generated_secret:
        data["webhook_secret"] = generated_secret
        notice = "This secret is shown once. Store it in the GitHub webhook configuration."
        data["webhook_secret_notice"] = notice
    return data


@router.patch("/workspaces/{workspace_id}/integrations/github")
def update_github_integration(
    workspace_id: str,
    payload: IntegrationUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id, Role.ADMIN)
    integration = _github_integration(db, workspace_id)
    if not integration:
        raise not_found("GitHub integration")
    if payload.auto_scan is not None:
        integration.auto_scan = payload.auto_scan
    if payload.post_pr_summary is not None:
        integration.post_pr_summary = payload.post_pr_summary
    if payload.webhook_secret:
        integration.webhook_secret_encrypted = encrypt_secret(payload.webhook_secret)
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="integration.github_updated",
        target_type="integration",
        target_id=integration.id,
        metadata=payload.model_dump(exclude_none=True, exclude={"webhook_secret"}),
        ip_address=client_ip(request),
    )
    db.commit()
    data = integration_dict(integration)
    data["webhook_url"] = _webhook_url()
    return data


@router.delete("/workspaces/{workspace_id}/integrations/github")
def disconnect_github_integration(
    workspace_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id, Role.ADMIN)
    integration = _github_integration(db, workspace_id)
    if not integration:
        raise not_found("GitHub integration")
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="integration.github_disconnected",
        target_type="integration",
        target_id=integration.id,
        metadata={"account": integration.external_account},
        ip_address=client_ip(request),
    )
    db.delete(integration)
    db.commit()
    return {"ok": True}


@router.get("/workspaces/{workspace_id}/integrations/github/repositories")
def github_repositories(
    workspace_id: str,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    enforce_rate_limit(request, "github-repos", limit=30, window=3600)
    integration = _github_integration(db, workspace_id)
    token = decrypt_secret(integration.token_encrypted) if integration else None
    token = token or get_settings().github_token
    if not token:
        raise ApiError(400, "github_not_connected", "Connect a GitHub token first")
    try:
        repositories = list_repositories(token, limit=200)
    except GitHubError as exc:
        raise ApiError(exc.status_code, "github_error", exc.message) from exc
    return {
        "items": [
            {
                "id": item.get("id"),
                "full_name": item.get("full_name"),
                "private": bool(item.get("private")),
                "default_branch": item.get("default_branch"),
                "description": item.get("description"),
                "url": item.get("html_url"),
                "updated_at": item.get("updated_at"),
                "language": item.get("language"),
            }
            for item in repositories
        ]
    }


def _webhook_secrets(
    db: Session, repository: Repository | None, integration: Integration | None
) -> list[str]:
    secrets_found: list[str] = []
    if integration and integration.webhook_secret_encrypted:
        secret = decrypt_secret(integration.webhook_secret_encrypted)
        if secret:
            secrets_found.append(secret)
    if get_settings().github_webhook_secret:
        secrets_found.append(get_settings().github_webhook_secret)
    if not secrets_found and repository is None:
        # Ping events carry no repository; try all workspace secrets.
        integrations = db.scalars(
            select(Integration).where(Integration.provider == "github").limit(50)
        ).all()
        for candidate in integrations:
            if candidate.webhook_secret_encrypted:
                secret = decrypt_secret(candidate.webhook_secret_encrypted)
                if secret:
                    secrets_found.append(secret)
    return secrets_found


def _verify_any(secrets_found: list[str], body: bytes, signature: str | None) -> bool:
    return any(verify_webhook_signature(secret, body, signature) for secret in secrets_found)


@public_router.post("/webhooks/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(request: Request, db: Session = Depends(get_db)) -> dict:
    enforce_rate_limit(request, "github-webhook", limit=120, window=60)
    body = await _read_webhook_body(request)
    delivery_id = (request.headers.get("X-GitHub-Delivery") or "").strip()
    event = (request.headers.get("X-GitHub-Event") or "").strip()
    signature = request.headers.get("X-Hub-Signature-256")
    if not delivery_id or not event:
        raise bad_request("Missing GitHub webhook headers")
    if len(delivery_id) > 120:
        raise bad_request("GitHub delivery ID is too long")
    try:
        payload = json.loads(body.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise bad_request("Webhook payload is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise bad_request("Webhook payload must be a JSON object")

    repo_full_name = ""
    repository_payload = payload.get("repository")
    if isinstance(repository_payload, dict):
        repo_full_name = str(repository_payload.get("full_name") or "")
    repository = None
    integration = None
    if repo_full_name:
        candidates = db.scalars(
            select(Repository).where(Repository.full_name == repo_full_name)
        ).all()
        for candidate in candidates:
            candidate_integration = _github_integration(db, candidate.workspace_id)
            candidate_secrets = _webhook_secrets(db, candidate, candidate_integration)
            if candidate_secrets and _verify_any(candidate_secrets, body, signature):
                repository = candidate
                integration = candidate_integration
                break
        if repository is None:
            global_secret = get_settings().github_webhook_secret
            if global_secret and verify_webhook_signature(global_secret, body, signature):
                repository = candidates[0] if candidates else None
                if repository:
                    integration = _github_integration(db, repository.workspace_id)

    secrets_found = _webhook_secrets(db, repository, integration)
    if not secrets_found or not _verify_any(secrets_found, body, signature):
        raise ApiError(401, "invalid_signature", "Webhook signature verification failed")

    payload_hash = hashlib.sha256(body).hexdigest()
    existing = db.scalar(select(WebhookEvent).where(WebhookEvent.delivery_id == delivery_id))
    if existing:
        if existing.payload_hash != payload_hash:
            raise ApiError(409, "delivery_conflict", "GitHub delivery ID was reused with new data")
        if existing.event != event:
            raise ApiError(409, "delivery_conflict", "GitHub delivery event type changed on retry")
        if existing.status != "received":
            return {"ok": True, "duplicate": True}
        # GitHub retries a delivery when the receiver fails. If the first
        # request persisted the receipt but crashed before finishing, resume
        # it instead of permanently treating it as a completed duplicate.
        record = existing
    else:
        record = WebhookEvent(
            delivery_id=delivery_id,
            provider="github",
            event=event[:80],
            workspace_id=(
                repository.workspace_id
                if repository
                else (integration.workspace_id if integration else None)
            ),
            repository_id=repository.id if repository else None,
            payload_hash=payload_hash,
            status="received",
        )
        db.add(record)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(
                select(WebhookEvent).where(WebhookEvent.delivery_id == delivery_id)
            )
            if existing is None:
                raise
            if existing.payload_hash != payload_hash:
                raise ApiError(
                    409, "delivery_conflict", "GitHub delivery ID was reused with new data"
                ) from None
            if existing.event != event:
                raise ApiError(
                    409, "delivery_conflict", "GitHub delivery event type changed on retry"
                ) from None
            if existing.status != "received":
                return {"ok": True, "duplicate": True}
            record = existing

    if event == "ping":
        record.status = "processed"
        record.processed_at = utcnow()
        db.commit()
        return {"ok": True, "event": "ping"}

    if event == "pull_request" and repository is not None:
        action = str(payload.get("action") or "")
        pr = payload.get("pull_request")
        if action not in {"opened", "synchronize", "reopened"} or not isinstance(pr, dict):
            record.status = "ignored"
            record.error = f"Pull request action '{action}' does not trigger a scan"
            record.processed_at = utcnow()
            db.commit()
            return {"ok": True, "ignored": True}
        auto_scan = bool((repository.settings or {}).get("auto_scan")) or bool(
            integration and integration.auto_scan
        )
        if not auto_scan:
            record.status = "ignored"
            record.error = "Automatic scanning is disabled"
            record.processed_at = utcnow()
            db.commit()
            return {"ok": True, "ignored": True}
        raw_pr_number = pr.get("number") if pr.get("number") is not None else payload.get("number")
        try:
            pr_number = int(raw_pr_number) if raw_pr_number is not None else 0
        except (TypeError, ValueError):
            pr_number = 0
        head = pr.get("head")
        head_repo = head.get("repo") if isinstance(head, dict) else None
        source_full_name = (
            str(head_repo.get("full_name") or "") if isinstance(head_repo, dict) else ""
        )
        head_sha = str(head.get("sha") or "") if isinstance(head, dict) else ""
        head_ref = str(head.get("ref") or "") if isinstance(head, dict) else ""
        base = pr.get("base")
        base_sha = str(base.get("sha") or "") if isinstance(base, dict) else ""
        if not re.fullmatch(r"[0-9a-fA-F]{40}", base_sha):
            base_sha = ""
        try:
            validate_full_name(source_full_name)
        except ApiError:
            source_full_name = ""
        if (
            pr_number <= 0
            or not source_full_name
            or not re.fullmatch(r"[0-9a-fA-F]{40}", head_sha)
        ):
            record.status = "ignored"
            record.error = "Pull request number, head repository, or commit is unavailable"
            record.processed_at = utcnow()
            db.commit()
            return {"ok": True, "ignored": True}
        job = enqueue_job(
            db,
            job_type="index_repository",
            payload={
                "repository_id": repository.id,
                "scan_after": True,
                "trigger": "pull_request",
                "pr_number": pr_number,
                "head_ref": head_ref,
                "head_sha": head_sha,
                "base_sha": base_sha,
                "source_full_name": source_full_name,
                "source_ref": head_sha,
            },
            workspace_id=repository.workspace_id,
            repository_id=repository.id,
            created_by_id=None,
            message=f"Queued by GitHub PR #{pr_number}",
            dedupe_key=(
                f"pull_request:{pr_number}:{source_full_name.lower()}:{head_sha.lower()}"
            ),
            dedupe=True,
        )
        record.status = "queued"
        record.error = redact_text(f"Queued PR #{pr_number} job {job.id}", max_length=300)
        record.processed_at = utcnow()
        db.commit()
        return {"ok": True, "queued": True, "job_id": job.id, "pr_number": pr_number}

    if event != "push" or repository is None:
        record.status = "ignored"
        record.error = "Event is not a push for a connected repository"
        record.processed_at = utcnow()
        db.commit()
        return {"ok": True, "ignored": True}

    ref = str(payload.get("ref") or "")
    after = str(payload.get("after") or "")
    branch = ref.removeprefix("refs/heads/")
    expected_branch = (repository.settings or {}).get("ref") or repository.default_branch
    if payload.get("deleted") or not after or after == "0" * 40:
        record.status = "ignored"
        record.error = "Branch deletion or empty commit"
        record.processed_at = utcnow()
        db.commit()
        return {"ok": True, "ignored": True}
    if expected_branch and branch != expected_branch:
        record.status = "ignored"
        record.error = f"Push to {branch or 'unknown'} does not match the tracked branch"
        record.processed_at = utcnow()
        db.commit()
        return {"ok": True, "ignored": True}
    if after == repository.last_indexed_commit:
        record.status = "ignored"
        record.error = "Commit is already indexed"
        record.processed_at = utcnow()
        db.commit()
        return {"ok": True, "ignored": True}
    auto_scan = bool((repository.settings or {}).get("auto_scan")) or bool(
        integration and integration.auto_scan
    )
    if not auto_scan:
        record.status = "ignored"
        record.error = "Automatic scanning is disabled"
        record.processed_at = utcnow()
        db.commit()
        return {"ok": True, "ignored": True}

    repository.settings = {**(repository.settings or {}), "ref": expected_branch or branch}
    repository.status = "indexing"
    job = enqueue_job(
        db,
        job_type="index_repository",
        payload={"repository_id": repository.id, "scan_after": True, "trigger": "push"},
        workspace_id=repository.workspace_id,
        repository_id=repository.id,
        created_by_id=None,
        message="Queued by GitHub push",
        dedupe_key=f"push:{expected_branch}:{after}",
        dedupe=True,
    )
    record.status = "queued"
    record.error = redact_text(f"Queued job {job.id}", max_length=300)
    record.processed_at = utcnow()
    db.commit()
    return {"ok": True, "queued": True, "job_id": job.id}
