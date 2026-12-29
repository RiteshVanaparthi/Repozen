"""Production configuration must reject credentials and origins with unsafe defaults."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from repozen.config import Settings


def _production_settings(**overrides: object) -> Settings:
    db_password = "db-" + "a" * 61
    values: dict[str, object] = {
        "environment": "production",
        "secret_key": "secret-" + "s" * 57,
        "encryption_key": "encrypt-" + "e" * 56,
        "secure_cookies": True,
        "database_url": f"postgresql+psycopg://repozen:{db_password}@postgres:5432/repozen",
        "job_queue": "rq",
        "redis_url": "redis://redis:6379/0",
        "public_web_url": "https://repozen.example.com",
        "allowed_origins": ["https://repozen.example.com"],
        "mail_host": "smtp.example.com",
        "mail_from": "noreply@example.com",
        "mail_security": "starttls",
        "ollama_base_url": "http://ollama:11434",
        "ollama_allowed_hosts": ["ollama"],
    }
    values.update(overrides)
    return Settings(**values)


def test_production_settings_accept_secure_configuration() -> None:
    settings = _production_settings()
    assert settings.public_web_url == "https://repozen.example.com"
    assert settings.is_production


@pytest.mark.parametrize(
    ("origins", "expected"),
    [
        (
            "http://localhost:8080,http://127.0.0.1:8080",
            ["http://localhost:8080", "http://127.0.0.1:8080"],
        ),
        (
            '["http://localhost:8080", "http://127.0.0.1:8080/"]',
            ["http://localhost:8080", "http://127.0.0.1:8080"],
        ),
    ],
)
def test_allowed_origins_environment_accepts_csv_and_json(
    monkeypatch: pytest.MonkeyPatch, origins: str, expected: list[str]
) -> None:
    monkeypatch.setenv("REPOZEN_ALLOWED_ORIGINS", origins)

    settings = Settings(_env_file=None)

    assert settings.allowed_origins == expected


@pytest.mark.parametrize(
    ("overrides", "expected_message"),
    [
        (
            {"database_url": "postgresql+psycopg://repozen:repozen_dev_password@postgres:5432/repozen"},
            "strong password of at least 32 characters",
        ),
        ({"public_web_url": "http://repozen.example.com"}, "public HTTPS origin"),
        (
            {"allowed_origins": ["https://repozen.example.com", "http://localhost:5173"]},
            "only public HTTPS origins",
        ),
        (
            {"allowed_origins": ["https://other.example.com"]},
            "must include REPOZEN_PUBLIC_WEB_URL",
        ),
        ({"encryption_key": "too-short"}, "must be at least 32 characters"),
        ({"mail_host": "", "mail_from": ""}, "are required in production"),
        ({"mail_security": "none"}, "must use starttls or ssl"),
        ({"mail_username": "mailer"}, "must be set together"),
        ({"mail_from": "bad-address"}, "must be a valid email address"),
        (
            {"ollama_allowed_hosts": []},
            "REPOZEN_OLLAMA_ALLOWED_HOSTS must be non-empty",
        ),
        (
            {"ollama_base_url": "http://other.internal:11434", "ollama_allowed_hosts": ["ollama"]},
            "must be listed in REPOZEN_OLLAMA_ALLOWED_HOSTS",
        ),
        (
            {"ollama_base_url": "http://169.254.169.254/latest/meta-data"},
            "safe non-metadata",
        ),
    ],
)
def test_production_settings_reject_unsafe_values(
    overrides: dict[str, object], expected_message: str
) -> None:
    with pytest.raises(ValidationError) as exc_info:
        _production_settings(**overrides)

    assert expected_message in str(exc_info.value)
