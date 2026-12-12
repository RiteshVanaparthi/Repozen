"""Secure SMTP delivery for account and workspace transactional messages."""

from __future__ import annotations

import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import parseaddr

from repozen.config import Settings, get_settings


class EmailDeliveryError(RuntimeError):
    """A transactional email could not be delivered safely."""


def send_transactional_email(*, to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.email_configured:
        raise EmailDeliveryError("Transactional email is not configured")
    validate_email_headers(to=to, subject=subject, mail_from=settings.mail_from)
    if settings.mail_security == "none" and settings.mail_username:
        raise EmailDeliveryError("SMTP authentication requires TLS")

    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    try:
        if settings.mail_security == "ssl":
            with smtplib.SMTP_SSL(
                settings.mail_host,
                settings.mail_port,
                timeout=settings.mail_timeout_seconds,
                context=ssl.create_default_context(),
            ) as client:
                _authenticate_and_send(client, settings, message)
        else:
            with smtplib.SMTP(
                settings.mail_host,
                settings.mail_port,
                timeout=settings.mail_timeout_seconds,
            ) as client:
                if settings.mail_security == "starttls":
                    client.ehlo()
                    client.starttls(context=ssl.create_default_context())
                    client.ehlo()
                _authenticate_and_send(client, settings, message)
    except EmailDeliveryError:
        raise
    except Exception:
        # Provider exceptions may include message fragments, addresses, or credentials.
        raise EmailDeliveryError("Transactional email delivery failed") from None


def validate_email_headers(*, to: str, subject: str, mail_from: str | None = None) -> None:
    settings = get_settings()
    sender = mail_from or settings.mail_from
    if (
        any("\r" in value or "\n" in value for value in (to, subject, sender))
        or not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", parseaddr(sender)[1])
        or not re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", parseaddr(to)[1])
    ):
        raise EmailDeliveryError("Invalid transactional email header")
    if len(to) > 320 or len(subject) > 300:
        raise EmailDeliveryError("Invalid transactional email header")


def _authenticate_and_send(
    client: smtplib.SMTP | smtplib.SMTP_SSL, settings: Settings, message: EmailMessage
) -> None:
    if settings.mail_username:
        client.login(settings.mail_username, settings.mail_password)
    client.send_message(message)
