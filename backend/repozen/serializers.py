"""Response serializers shared by API routes."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from repozen.db import as_utc, utcnow
from repozen.models import (
    AIProviderConfig,
    AuditLog,
    Dependency,
    Finding,
    FindingComment,
    FindingStateHistory,
    Integration,
    Invitation,
    Job,
    Notification,
    Repository,
    Scan,
    ScannerRun,
    Workspace,
    WorkspaceMember,
)


def iso(value: datetime | None) -> str | None:
    dt = as_utc(value)
    if dt is None:
        return None
    return dt.isoformat().replace("+00:00", "Z")


def user_dict(user: Any) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "created_at": iso(user.created_at),
        "last_login_at": iso(user.last_login_at),
    }


def workspace_dict(workspace: Workspace, role: str | None = None) -> dict[str, Any]:
    data = {
        "id": workspace.id,
        "name": workspace.name,
        "slug": workspace.slug,
        "description": workspace.description,
        "settings": workspace.settings or {},
        "created_at": iso(workspace.created_at),
        "updated_at": iso(workspace.updated_at),
    }
    if role:
        data["role"] = role
    return data


def member_dict(member: WorkspaceMember, user: Any) -> dict[str, Any]:
    return {
        "id": member.id,
        "user_id": member.user_id,
        "email": user.email if user else "",
        "name": user.name if user else "",
        "role": member.role,
        "created_at": iso(member.created_at),
    }


def invitation_dict(
    invitation: Invitation,
    invite_url: str | None = None,
    email_delivery: str | None = None,
) -> dict[str, Any]:
    data = {
        "id": invitation.id,
        "email": invitation.email,
        "role": invitation.role,
        "expires_at": iso(invitation.expires_at),
        "accepted_at": iso(invitation.accepted_at),
        "created_at": iso(invitation.created_at),
    }
    if invite_url:
        data["invite_url"] = invite_url
    if email_delivery is not None:
        data["email_delivery"] = email_delivery
    return data


def repository_dict(repo: Repository, *, latest_scan: Scan | None = None) -> dict[str, Any]:
    data = {
        "id": repo.id,
        "workspace_id": repo.workspace_id,
        "provider": repo.provider,
        "external_id": repo.external_id,
        "owner": repo.owner,
        "name": repo.name,
        "full_name": repo.full_name,
        "url": repo.url,
        "visibility": repo.visibility,
        "default_branch": repo.default_branch,
        "status": repo.status,
        "last_indexed_commit": repo.last_indexed_commit,
        "languages": repo.languages or {},
        "size_bytes": repo.size_bytes,
        "error": repo.error,
        "settings": repo.settings or {},
        "last_scanned_at": iso(repo.last_scanned_at),
        "created_at": iso(repo.created_at),
        "updated_at": iso(repo.updated_at),
    }
    if latest_scan:
        data["latest_scan"] = scan_dict(latest_scan)
    return data


def scan_dict(scan: Scan, runs: Sequence[ScannerRun] | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": scan.id,
        "workspace_id": scan.workspace_id,
        "repository_id": scan.repository_id,
        "commit_sha": scan.commit_sha,
        "trigger": scan.trigger,
        "status": scan.status,
        "scanners": scan.scanners or [],
        "stats": scan.stats or {},
        "error": scan.error,
        "created_at": iso(scan.created_at),
        "started_at": iso(scan.started_at),
        "finished_at": iso(scan.finished_at),
    }
    if runs is not None:
        data["scanner_runs"] = [scanner_run_dict(run) for run in runs]
    return data


def scanner_run_dict(run: ScannerRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "scanner": run.scanner,
        "version": run.version,
        "status": run.status,
        "exit_code": run.exit_code,
        "warnings": run.warnings or [],
        "stats": run.stats or {},
        "error": run.error,
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
    }


def finding_summary(finding: Finding, repository_name: str = "") -> dict[str, Any]:
    evidence = finding.evidence or {}
    return {
        "id": finding.id,
        "repository_id": finding.repository_id,
        "repository_name": repository_name,
        "category": finding.category,
        "scanner": finding.scanner,
        "rule_id": finding.rule_id,
        "title": finding.title,
        "severity": finding.severity,
        "source_severity": finding.source_severity,
        "confidence": finding.confidence,
        "priority_score": finding.priority_score,
        "priority_factors": finding.priority_factors or [],
        "status": finding.status,
        "package_name": finding.package_name,
        "package_version": finding.package_version,
        "path": evidence.get("path"),
        "start_line": evidence.get("start_line"),
        "fix_available": finding.fix_available,
        "fixed_version": finding.fixed_version,
        "occurrence_count": finding.occurrence_count,
        "assignee_id": finding.assignee_id,
        "labels": finding.labels or [],
        "suppressed_until": iso(finding.suppressed_until),
        "suppression_active": bool(
            finding.suppressed_until is not None and finding.suppressed_until > utcnow()
        ),
        "created_at": iso(finding.created_at),
        "updated_at": iso(finding.updated_at),
    }


def finding_detail(
    finding: Finding,
    *,
    repository_name: str = "",
    assignee: Any | None = None,
    history: list[dict[str, Any]] | None = None,
    comments: list[dict[str, Any]] | None = None,
    occurrences: list[dict[str, Any]] | None = None,
    suppressions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    data = finding_summary(finding, repository_name)
    data.update(
        {
            "description": finding.description,
            "remediation": finding.remediation,
            "evidence": finding.evidence or {},
            "references": finding.references or [],
            "package_ecosystem": finding.package_ecosystem,
            "manifest_path": finding.manifest_path,
            "first_seen_scan_id": finding.first_seen_scan_id,
            "last_seen_scan_id": finding.last_seen_scan_id,
            "due_date": iso(finding.due_date),
            "assignee": user_dict(assignee) if assignee else None,
            "history": history or [],
            "comments": comments or [],
            "occurrences": occurrences or [],
            "suppressions": suppressions or [],
        }
    )
    return data


def state_history_dict(entry: FindingStateHistory) -> dict[str, Any]:
    return {
        "id": entry.id,
        "from_status": entry.from_status,
        "to_status": entry.to_status,
        "actor_id": entry.actor_id,
        "actor_label": entry.actor_label,
        "reason": entry.reason,
        "created_at": iso(entry.created_at),
    }


def comment_dict(comment: FindingComment) -> dict[str, Any]:
    return {
        "id": comment.id,
        "author_id": comment.author_id,
        "author_label": comment.author_label,
        "body": comment.body,
        "created_at": iso(comment.created_at),
        "updated_at": iso(comment.updated_at),
    }


def dependency_dict(dep: Dependency) -> dict[str, Any]:
    return {
        "id": dep.id,
        "ecosystem": dep.ecosystem,
        "name": dep.name,
        "version": dep.version,
        "requirement": dep.requirement,
        "direct": dep.direct,
        "scope": dep.scope,
        "manifest_path": dep.manifest_path,
        "depth": dep.depth,
        "metadata": dep.metadata_json or {},
    }


def notification_dict(notification: Notification) -> dict[str, Any]:
    return {
        "id": notification.id,
        "type": notification.type,
        "title": notification.title,
        "body": notification.body,
        "level": notification.level,
        "link": notification.link,
        "read_at": iso(notification.read_at),
        "created_at": iso(notification.created_at),
    }


def job_dict(job: Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "type": job.type,
        "status": job.status,
        "progress": job.progress,
        "message": job.message,
        "error": job.error,
        "cancel_requested": job.cancel_requested,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
        "result": job.result or {},
    }


def audit_dict(entry: AuditLog) -> dict[str, Any]:
    return {
        "id": entry.id,
        "action": entry.action,
        "actor_id": entry.actor_id,
        "actor_label": entry.actor_label,
        "target_type": entry.target_type,
        "target_id": entry.target_id,
        "metadata": entry.metadata_json or {},
        "ip_address": entry.ip_address,
        "created_at": iso(entry.created_at),
    }


def ai_config_dict(config: AIProviderConfig | None) -> dict[str, Any]:
    if not config:
        return {
            "provider": "disabled",
            "base_url": None,
            "model": None,
            "has_api_key": False,
            "external_enabled": False,
            "disclosure_ack_at": None,
        }
    return {
        "provider": config.provider,
        "base_url": config.base_url,
        "model": config.model,
        "has_api_key": bool(config.api_key_encrypted),
        "external_enabled": config.external_enabled,
        "disclosure_ack_at": iso(config.disclosure_ack_at),
        "updated_at": iso(config.updated_at),
    }


def integration_dict(integration: Integration | None) -> dict[str, Any]:
    if not integration:
        return {"connected": False, "provider": "github"}
    return {
        "connected": bool(integration.token_encrypted or integration.kind == "app"),
        "provider": integration.provider,
        "kind": integration.kind,
        "external_account": integration.external_account,
        "auto_scan": integration.auto_scan,
        "post_pr_summary": integration.post_pr_summary,
        "has_webhook_secret": bool(integration.webhook_secret_encrypted),
        "status": integration.status,
        "scopes": integration.scopes or [],
        "created_at": iso(integration.created_at),
        "updated_at": iso(integration.updated_at),
    }
