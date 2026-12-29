"""Pydantic request/response schemas for the public API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from repozen.constants import (
    AIProvider,
    Category,
    Confidence,
    FindingStatus,
    Role,
    Severity,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=256)
    name: str = Field(default="", max_length=120)
    workspace_name: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    preferences: NotificationSettings | None = None


class UserOut(ORMModel):
    id: str
    email: str
    name: str
    created_at: datetime


class WorkspaceBrief(ORMModel):
    id: str
    name: str
    slug: str
    role: str


class MeResponse(BaseModel):
    user: UserOut
    workspaces: list[WorkspaceBrief]
    csrf_token: str


class SessionOut(ORMModel):
    id: str
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    ip_address: str | None = None
    user_agent: str | None = None
    current: bool = False


# ---------------------------------------------------------------------------
# Workspaces and members
# ---------------------------------------------------------------------------


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class WorkspaceSettingsUpdate(BaseModel):
    scanners: dict[str, bool] | None = None
    notify_severity: Literal["critical", "high", "medium", "low", "info"] | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    allow_external_ai: bool | None = None
    security_policy: SecurityPolicyUpdate | None = None


class SecurityPolicyUpdate(BaseModel):
    severity_threshold: Literal["critical", "high", "medium", "low", "info"] | None = None
    blocked_licenses: list[str] | None = Field(default=None, max_length=100)
    unknown_license_is_violation: bool | None = None
    required_scanners: list[Literal["dependency", "secret", "sast"]] | None = Field(
        default=None, max_length=3
    )

    @field_validator("blocked_licenses")
    @classmethod
    def _normalize_licenses(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        normalized = [license_id.strip() for license_id in value]
        if any(not license_id or len(license_id) > 120 for license_id in normalized):
            raise ValueError("license identifiers must contain 1 to 120 characters")
        return list(dict.fromkeys(normalized))


class InviteCreate(BaseModel):
    email: EmailStr
    role: Literal["admin", "developer", "viewer"] = "viewer"


class InvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    name: str = Field(default="", max_length=120)
    password: str | None = Field(default=None, min_length=10, max_length=256)


class MemberUpdate(BaseModel):
    role: Literal["owner", "admin", "developer", "viewer"]


class MemberOut(BaseModel):
    id: str
    user_id: str
    email: str
    name: str
    role: Role
    created_at: datetime


class InvitationOut(BaseModel):
    id: str
    email: str
    role: Role
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime
    invite_url: str | None = None
    email_delivery: Literal["queued", "sent", "failed", "cancelled", "not_configured"] | None = None


# ---------------------------------------------------------------------------
# Repositories and scans
# ---------------------------------------------------------------------------


class GithubConnectRequest(BaseModel):
    full_name: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=200)
    branch: str | None = Field(default=None, max_length=120)
    visibility: Literal["public", "private"] = "private"


class LocalConnectRequest(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    name: str | None = Field(default=None, max_length=160)


class RepositoryUpdate(BaseModel):
    default_branch: str | None = Field(default=None, max_length=120)
    auto_scan: bool | None = None


class ScanCreate(BaseModel):
    scanners: list[Literal["dependency", "secret", "sast"]] | None = None
    trigger: Literal["manual"] = "manual"


class FindingUpdate(BaseModel):
    status: FindingStatus | None = None
    assignee_id: str | None = None
    due_date: datetime | None = None
    labels: list[str] | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=4000)


class FindingBulkUpdate(BaseModel):
    finding_ids: list[str] = Field(min_length=1, max_length=500)
    status: FindingStatus | None = None
    assignee_id: str | None = None
    note: str | None = Field(default=None, max_length=4000)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class SuppressionCreate(BaseModel):
    owner_id: str = Field(min_length=1, max_length=36)
    reason: str = Field(min_length=5, max_length=2000)
    expires_at: datetime

    @field_validator("reason")
    @classmethod
    def _validate_reason(cls, value: str) -> str:
        reason = value.strip()
        if len(reason) < 5:
            raise ValueError("reason must contain at least 5 non-whitespace characters")
        return reason


class RemediationVerificationCreate(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


# ---------------------------------------------------------------------------
# GitHub integration and AI
# ---------------------------------------------------------------------------


class IntegrationConnect(BaseModel):
    token: str = Field(min_length=10, max_length=500)
    webhook_secret: str | None = Field(default=None, min_length=8, max_length=200)
    auto_scan: bool = False
    post_pr_summary: bool = False


class IntegrationUpdate(BaseModel):
    auto_scan: bool | None = None
    post_pr_summary: bool | None = None
    webhook_secret: str | None = Field(default=None, min_length=8, max_length=200)


class AIConfigUpdate(BaseModel):
    provider: Literal["disabled", "ollama", "openai_compatible"] = "disabled"
    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=200)
    api_key: str | None = Field(default=None, max_length=500)
    external_enabled: bool = False
    disclosure_ack: bool = False

    @field_validator("base_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        if value and not value.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        return value


class AIAnswerRequest(BaseModel):
    repository_id: str
    question: str = Field(min_length=3, max_length=4000)
    preview_only: bool = False


class AIFindingRequest(BaseModel):
    finding_id: str
    preview_only: bool = False


class AISummariseScanRequest(BaseModel):
    scan_id: str
    preview_only: bool = False


class FindingEvidenceOut(BaseModel):
    path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    snippet: str | None = None
    package: str | None = None
    version: str | None = None
    manifest_path: str | None = None
    advisory_ids: list[str] = Field(default_factory=list)
    fixed_versions: list[str] = Field(default_factory=list)


class FindingSummary(ORMModel):
    id: str
    repository_id: str
    repository_name: str = ""
    category: Category
    scanner: str
    rule_id: str
    title: str
    severity: Severity
    source_severity: Severity
    confidence: Confidence
    priority_score: float
    status: FindingStatus
    package_name: str | None = None
    package_version: str | None = None
    path: str | None = None
    start_line: int | None = None
    fix_available: bool = False
    occurrence_count: int = 1
    assignee_id: str | None = None
    created_at: datetime
    updated_at: datetime


class NotificationSettings(BaseModel):
    notify_severity: Literal["critical", "high", "medium", "low", "info"] = "high"
    email_enabled: bool = False


class ReportRequest(BaseModel):
    format: Literal["json", "csv", "sarif", "html", "pdf"] = "json"
    repository_id: str | None = None


class ExportRequest(BaseModel):
    format: Literal["csv", "json", "sarif"] = "csv"
    repository_id: str | None = None
    status: list[str] | None = None
    severity: list[str] | None = None
    category: list[str] | None = None


class SearchResult(BaseModel):
    path: str
    start_line: int
    end_line: int
    language: str
    snippet: str
    score: float = 0.0


AI_PROVIDERS = [p.value for p in AIProvider]
