"""Application configuration.

All settings are environment driven. Production deployments must provide an
explicit secret key and encryption key; the development defaults are clearly
marked and rejected when REPOZEN_ENVIRONMENT=production.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import sys
import urllib.parse
from email.utils import parseaddr
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent

DEV_SECRET = "dev-only-insecure-secret-change-me"  # noqa: S105 - rejected in production


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="REPOZEN_",
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Core
    app_name: str = "Repozen"
    environment: Literal["development", "test", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    public_web_url: str = "http://localhost:5173"

    # Security
    secret_key: str = DEV_SECRET
    encryption_key: str = ""  # Fernet key; derived from secret_key in dev
    session_cookie_name: str = "repozen_session"
    csrf_cookie_name: str = "repozen_csrf"
    session_ttl_hours: int = 12
    session_absolute_days: int = 30
    secure_cookies: bool = False
    allowed_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Rate limiting
    rate_limit_enabled: bool = True
    login_rate_limit: int = 10
    login_rate_window_seconds: int = 900
    login_ip_rate_limit: int = 50
    login_ip_rate_window_seconds: int = 900
    api_rate_limit: int = 600
    api_rate_window_seconds: int = 60

    # Database / queue
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'repozen.db').as_posix()}"
    auto_create_schema: bool = True
    redis_url: str = ""
    job_queue: Literal["inline", "rq"] = "inline"
    worker_poll_seconds: float = 2.0

    # Storage limits
    data_dir: Path = BACKEND_DIR / "data"
    upload_max_mb: int = 50
    archive_max_file_mb: int = 25
    repo_download_max_mb: int = 200
    snapshot_keep: int = 2
    allow_local_paths: bool = False
    repo_max_files: int = 20000
    repo_max_total_uncompressed_mb: int = 500
    repo_max_compression_ratio: int = 200
    file_max_bytes: int = 1_000_000
    indexed_content_max_bytes: int = 20_000_000
    upload_quota_mb_per_workspace: int = 500

    # Scanners
    osv_enabled: bool = True
    osv_api_url: str = "https://api.osv.dev/v1"
    osv_timeout_seconds: int = 30
    osv_cache_hours: int = 24
    osv_max_batch: int = 200
    outdated_check_enabled: bool = True
    outdated_cache_hours: int = 24
    scanner_timeout_seconds: int = 300
    gitleaks_path: str = "gitleaks"
    semgrep_path: str = "semgrep"
    builtin_scanners: bool = True

    # Jobs
    job_timeout_seconds: int = 1800
    scan_concurrency: int = 2
    inline_job_workers: int = 2

    # GitHub
    github_token: str = ""
    github_api_url: str = "https://api.github.com"
    github_client_id: str = ""
    github_client_secret: str = ""
    github_webhook_secret: str = ""

    # Transactional email (password resets and workspace invitations)
    mail_host: str = ""
    mail_port: int = Field(default=587, ge=1, le=65535)
    mail_username: str = ""
    mail_password: str = ""
    mail_from: str = ""
    mail_security: Literal["starttls", "ssl", "none"] = "starttls"
    mail_timeout_seconds: float = Field(default=10, gt=0, le=60)

    # AI
    ollama_base_url: str = "http://localhost:11434"
    ollama_allowed_hosts: Annotated[list[str], NoDecode] = []
    ai_request_timeout_seconds: int = 120
    ai_external_max_context_chars: int = 24_000
    ai_enabled: bool = True

    # Dev-only helpers
    expose_auth_tokens: bool | None = None  # reset/invite tokens in API responses
    seed_demo: bool = False
    demo_password: str = "RepozenDemo!2024"  # noqa: S105 - dev demo account only

    @field_validator("allowed_origins", "ollama_allowed_hosts", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            raw = value.strip()
            value = json.loads(raw) if raw.startswith("[") else raw.split(",")
        if isinstance(value, list):
            return [
                part.strip().rstrip("/") if isinstance(part, str) else part for part in value
            ]
        return value

    @field_validator("public_web_url")
    @classmethod
    def _normalize_public_web_url(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_test(self) -> bool:
        return self.environment == "test"

    @property
    def expose_tokens(self) -> bool:
        if self.expose_auth_tokens is not None:
            return self.expose_auth_tokens
        return not self.is_production

    @property
    def email_configured(self) -> bool:
        return bool(self.mail_host.strip() and self.mail_from.strip())

    @property
    def fernet_key(self) -> bytes:
        """Return a usable Fernet key.

        In development a stable key is derived from the secret key so encrypted
        values survive restarts. Production requires REPOZEN_ENCRYPTION_KEY.
        """
        import base64
        import hashlib

        raw = self.encryption_key
        if raw:
            key = raw.encode()
            # Accept arbitrary high-entropy strings by deriving a Fernet key.
            if len(key) == 44:
                try:
                    base64.urlsafe_b64decode(key)
                    return key
                except ValueError:
                    # Not a valid Fernet key; derive a deterministic one below.
                    pass
            return base64.urlsafe_b64encode(hashlib.sha256(key).digest())
        return base64.urlsafe_b64encode(hashlib.sha256(self.secret_key.encode()).digest())

    @model_validator(mode="after")
    def _production_checks(self) -> Settings:
        if self.environment == "production":
            problems: list[str] = []
            if self.secret_key in {DEV_SECRET, "", "changeme"}:
                problems.append("REPOZEN_SECRET_KEY must be set to a strong random value")
            if len(self.secret_key) < 32:
                problems.append("REPOZEN_SECRET_KEY must be at least 32 characters")
            if len(self.encryption_key) < 32:
                problems.append("REPOZEN_ENCRYPTION_KEY must be at least 32 characters")
            if self.encryption_key == self.secret_key:
                problems.append("REPOZEN_ENCRYPTION_KEY must differ from REPOZEN_SECRET_KEY")
            if not self.secure_cookies:
                problems.append("REPOZEN_SECURE_COOKIES must be true in production")
            if not self.database_url.startswith("postgresql"):
                problems.append("PostgreSQL is required in production")
            else:
                try:
                    db_password = make_url(self.database_url).password or ""
                except (ArgumentError, ValueError, TypeError):
                    db_password = ""
                if len(db_password) < 32:
                    problems.append(
                        "Production PostgreSQL URL must contain a strong password "
                        "of at least 32 characters"
                    )
            if self.job_queue != "rq":
                problems.append("REPOZEN_JOB_QUEUE=rq is required in production")
            if self.seed_demo:
                problems.append("REPOZEN_SEED_DEMO must not be enabled in production")
            if not self.email_configured:
                problems.append(
                    "REPOZEN_MAIL_HOST and REPOZEN_MAIL_FROM are required in production"
                )
            elif self.mail_security == "none":
                problems.append("REPOZEN_MAIL_SECURITY must use starttls or ssl in production")
            if bool(self.mail_username) != bool(self.mail_password):
                problems.append(
                    "REPOZEN_MAIL_USERNAME and REPOZEN_MAIL_PASSWORD must be set together"
                )
            if self.mail_from and (
                "\r" in self.mail_from
                or "\n" in self.mail_from
                or not re.fullmatch(
                    r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", parseaddr(self.mail_from)[1]
                )
            ):
                problems.append("REPOZEN_MAIL_FROM must be a valid email address")
            if not self._is_production_https_url(self.public_web_url):
                problems.append(
                    "REPOZEN_PUBLIC_WEB_URL must be a public HTTPS origin in production"
                )
            normalized_origins = {origin.rstrip("/") for origin in self.allowed_origins}
            if not normalized_origins or any(
                not self._is_production_https_url(origin) for origin in normalized_origins
            ):
                problems.append("REPOZEN_ALLOWED_ORIGINS must contain only public HTTPS origins")
            if self.public_web_url.rstrip("/") not in normalized_origins:
                problems.append("REPOZEN_ALLOWED_ORIGINS must include REPOZEN_PUBLIC_WEB_URL")
            parsed_ollama = urllib.parse.urlsplit(self.ollama_base_url)
            if (
                parsed_ollama.scheme not in {"http", "https"}
                or not parsed_ollama.hostname
                or parsed_ollama.username
                or parsed_ollama.password
                or parsed_ollama.hostname.lower().strip("[]")
                in {
                    "169.254.169.254",
                    "fd00:ec2::254",
                    "metadata.google.internal",
                    "metadata.goog",
                    "instance-data",
                }
            ):
                problems.append("REPOZEN_OLLAMA_BASE_URL must be a safe non-metadata HTTP(S) URL")
            if self.ai_enabled:
                allowed_ollama_hosts = {
                    host.strip().lower().strip("[]")
                    for host in self.ollama_allowed_hosts
                    if host.strip()
                }
                if not allowed_ollama_hosts:
                    problems.append(
                        "REPOZEN_OLLAMA_ALLOWED_HOSTS must be non-empty when AI is enabled "
                        "in production"
                    )
                elif (
                    parsed_ollama.hostname
                    and parsed_ollama.hostname.lower().strip("[]") not in allowed_ollama_hosts
                ):
                    problems.append(
                        "REPOZEN_OLLAMA_BASE_URL host must be listed in "
                        "REPOZEN_OLLAMA_ALLOWED_HOSTS"
                    )
            if problems:
                raise ValueError("Invalid production configuration: " + "; ".join(problems))
        if self.job_queue == "rq" and not self.redis_url:
            raise ValueError("REPOZEN_REDIS_URL is required when REPOZEN_JOB_QUEUE=rq")
        return self

    @staticmethod
    def _is_production_https_url(value: str) -> bool:
        try:
            parsed = urllib.parse.urlsplit(value)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError:
            return False
        if (
            parsed.scheme != "https"
            or not hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or "*" in hostname
        ):
            return False
        host = hostname.lower().rstrip(".")
        if host == "localhost" or host.endswith((".localhost", ".local")):
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address and (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
        ):
            return False
        return port is None or 1 <= port <= 65535

    def ensure_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.data_dir / "uploads",
            self.data_dir / "repos",
            self.data_dir / "tmp",
        ):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings


def generate_dev_secret() -> str:
    """Utility for local setup scripts."""
    return secrets.token_urlsafe(48)


def running_tests() -> bool:
    return os.getenv("REPOZEN_ENVIRONMENT") == "test" or "pytest" in sys.modules
