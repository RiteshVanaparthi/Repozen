"""SMTP delivery must use secure transport and avoid leaking provider details."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from repozen.services import email as email_service


def _settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "email_configured": True,
        "mail_host": "smtp.example.com",
        "mail_port": 587,
        "mail_username": "mailer",
        "mail_password": "smtp-secret",
        "mail_from": "Repozen <noreply@example.com>",
        "mail_security": "starttls",
        "mail_timeout_seconds": 7,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_smtp_delivery_uses_starttls_and_sends_message(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []

    class FakeSMTP:
        def __init__(self, host, port, *, timeout):
            calls.append((host, port, timeout))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def ehlo(self):
            calls.append("ehlo")

        def starttls(self, *, context):
            calls.append(("starttls", context.check_hostname))

        def login(self, username, password):
            calls.append(("login", username, password))

        def send_message(self, message):
            calls.append(("message", message))

    monkeypatch.setattr(email_service, "get_settings", lambda: _settings())
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)

    email_service.send_transactional_email(
        to="user@example.com", subject="Reset", body="https://repozen.test/reset?token=secret"
    )

    message = next(
        value[1] for value in calls if isinstance(value, tuple) and value[0] == "message"
    )
    assert calls[:4] == [
        ("smtp.example.com", 587, 7),
        "ehlo",
        ("starttls", True),
        "ehlo",
    ]
    assert ("login", "mailer", "smtp-secret") in calls
    assert message["To"] == "user@example.com"
    assert "token=secret" in message.get_content()


def test_smtp_delivery_rejects_header_injection_and_sanitizes_provider_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(email_service, "get_settings", lambda: _settings())

    with pytest.raises(email_service.EmailDeliveryError, match="Invalid transactional email"):
        email_service.send_transactional_email(
            to="user@example.com\r\nBcc: attacker@example.com", subject="Reset", body="body"
        )

    class BrokenSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def ehlo(self):
            pass

        def starttls(self, *, context):
            pass

        def login(self, *_args):
            raise RuntimeError("smtp-secret and reset-token leaked by provider")

    monkeypatch.setattr(email_service.smtplib, "SMTP", BrokenSMTP)
    with pytest.raises(email_service.EmailDeliveryError) as exc_info:
        email_service.send_transactional_email(
            to="user@example.com", subject="Reset", body="secret"
        )
    assert "smtp-secret" not in str(exc_info.value)
    assert "reset-token" not in str(exc_info.value)


def test_smtp_delivery_refuses_unconfigured_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        email_service, "get_settings", lambda: _settings(email_configured=False)
    )
    with pytest.raises(email_service.EmailDeliveryError, match="not configured"):
        email_service.send_transactional_email(to="user@example.com", subject="Reset", body="x")


def test_smtp_authentication_is_never_sent_over_plaintext(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        email_service,
        "get_settings",
        lambda: _settings(mail_security="none", mail_username="mailer"),
    )
    with pytest.raises(email_service.EmailDeliveryError, match="requires TLS"):
        email_service.send_transactional_email(
            to="user@example.com", subject="Reset", body="secret"
        )
