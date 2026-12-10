"""Security primitives: password hashing, tokens, encryption, masking, rate limits."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from collections import deque
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from repozen.config import get_settings

logger = logging.getLogger("repozen.security")

_URL_USERINFO = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)[^/@\s]*@")

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, ValueError):
        return True


def validate_password_strength(password: str) -> list[str]:
    problems: list[str] = []
    if len(password) < 10:
        problems.append("Password must be at least 10 characters long")
    if len(password) > 256:
        problems.append("Password must be at most 256 characters long")
    if password.lower() in {"password", "password1", "1234567890", "qwertyuiop"}:
        problems.append("Password is too common")
    return problems


def new_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


# ---------------------------------------------------------------------------
# Symmetric encryption for stored integration/API secrets
# ---------------------------------------------------------------------------


def _fernet() -> Fernet:
    return Fernet(get_settings().fernet_key)


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str | None) -> str | None:
    if not ciphertext:
        return None
    try:
        return _fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


# ---------------------------------------------------------------------------
# Masking / redaction
# ---------------------------------------------------------------------------

_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?"
            r"-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
    ),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b")),
    ("aws_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("stripe_key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("bearer", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}")),
    (
        "password_assignment",
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|token)"
            r"\s*[:=]\s*['\"]?([^\s'\"<>]{8,})"
        ),
    ),
    (
        "jwt",
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ),
    ("url_credentials", _URL_USERINFO),
]


def mask_secret(value: str, keep: int = 4) -> str:
    """Return a safe masked representation; never expose the full value."""
    if not value:
        return ""
    if len(value) <= keep * 2:
        return "*" * 8
    return f"{value[:keep]}{'*' * 8}{value[-keep:]}"


def redact_text(text: str, *, max_length: int = 200_000) -> str:
    """Redact common credential shapes from logs, errors and exports."""
    if not text:
        return ""
    result = text[:max_length]
    for name, pattern in _SECRET_PATTERNS:
        if name == "password_assignment":
            result = pattern.sub(lambda m: f"{m.group(1)}={'*' * 8}", result)
        elif name == "url_credentials":
            result = pattern.sub(lambda m: f"{m.group(1)}***@", result)
        elif name == "bearer":
            result = pattern.sub("Bearer ********", result)
        else:
            result = pattern.sub(lambda m: mask_secret(m.group(0)), result)
    return result


def redact_url(url: str | None) -> str | None:
    if not url:
        return None
    return _URL_USERINFO.sub(lambda match: f"{match.group(1)}***@", url)


def safe_exception_message(exc: Exception) -> str:
    message = f"{type(exc).__name__}: {exc}"
    return redact_text(message, max_length=2000)


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


class RateLimiter:
    """Fixed-window rate limiter with an in-memory fallback.

    Redis is used when configured, making limits consistent across API
    instances. The in-memory path is intended for development and single
    process deployments and is documented as such.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._windows: dict[str, deque[float]] = {}
        self._redis: Any | None = None
        self._redis_checked = False

    def _get_redis(self) -> Any | None:
        if self._redis_checked:
            return self._redis
        self._redis_checked = True
        url = get_settings().redis_url
        if url:
            try:
                import redis

                client = redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
                client.ping()
                self._redis = client
            except Exception:
                logger.warning(
                    "Redis rate limiting unavailable; using in-process fallback",
                    exc_info=True,
                )
                self._redis = None
        return self._redis

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        if not get_settings().rate_limit_enabled:
            return True, 0
        client = self._get_redis()
        if client is not None:
            try:
                bucket = f"repozen:rl:{key}:{int(time.time()) // window_seconds}"
                count = client.incr(bucket)
                if count == 1:
                    client.expire(bucket, window_seconds + 1)
                if count > limit:
                    return False, window_seconds
                return True, 0
            except Exception:
                logger.warning(
                    "Redis rate limit operation failed; using in-process fallback",
                    exc_info=True,
                )
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            window = self._windows.setdefault(key, deque())
            while window and window[0] < cutoff:
                window.popleft()
            if len(window) >= limit:
                retry = max(1, int(window_seconds - (now - window[0])))
                return False, retry
            window.append(now)
            if len(self._windows) > 10_000:
                for stale_key in list(self._windows)[:1000]:
                    if not self._windows[stale_key]:
                        del self._windows[stale_key]
        return True, 0


rate_limiter = RateLimiter()
