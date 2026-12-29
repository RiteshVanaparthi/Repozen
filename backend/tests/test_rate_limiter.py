from __future__ import annotations

from types import SimpleNamespace

import redis
from starlette.requests import Request

from repozen.api import deps
from repozen.security import RateLimiter


def test_login_rate_limit_checks_account_and_client_ip(monkeypatch) -> None:
    settings = SimpleNamespace(
        login_rate_limit=10,
        login_rate_window_seconds=900,
        login_ip_rate_limit=50,
        login_ip_rate_window_seconds=900,
    )
    calls: list[tuple[str, int, int]] = []

    def check(key: str, limit: int, window: int) -> tuple[bool, int]:
        calls.append((key, limit, window))
        return True, 0

    monkeypatch.setattr(deps, "get_settings", lambda: settings)
    monkeypatch.setattr(deps.rate_limiter, "check", check)
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/login",
            "headers": [],
            "client": ("203.0.113.42", 12345),
            "server": ("repozen", 8000),
            "scheme": "http",
        }
    )

    deps.enforce_login_rate_limit(request, "Person@Example.com")

    assert calls == [
        ("login:account:person@example.com", 10, 900),
        ("login:ip:203.0.113.42", 50, 900),
    ]


def test_rate_limiter_fallback_is_bounded_and_prunes_expired_keys(monkeypatch) -> None:
    now = [100.0]
    monkeypatch.setattr("repozen.security.get_settings", lambda: SimpleNamespace(
        redis_url="", rate_limit_enabled=True
    ))
    monkeypatch.setattr("repozen.security.time.monotonic", lambda: now[0])
    limiter = RateLimiter(max_fallback_keys=2)

    assert limiter.check("first", 2, 10) == (True, 0)
    assert limiter.check("second", 2, 10) == (True, 0)
    assert limiter.check("third", 2, 10) == (False, 10)
    assert len(limiter._windows) == 2

    now[0] += 11
    assert limiter.check("third", 2, 10) == (True, 0)
    assert len(limiter._windows) == 1


def test_rate_limiter_retries_redis_after_initial_failure(monkeypatch) -> None:
    now = [100.0]
    monkeypatch.setattr("repozen.security.get_settings", lambda: SimpleNamespace(
        redis_url="redis://test", rate_limit_enabled=True
    ))
    monkeypatch.setattr("repozen.security.time.monotonic", lambda: now[0])
    attempts = 0

    class FakeRedis:
        def __init__(self, *, available: bool) -> None:
            self.available = available

        def ping(self) -> None:
            if not self.available:
                raise redis.ConnectionError("not ready")

        def incr(self, _key: str) -> int:
            return 1

        def expire(self, _key: str, _seconds: int) -> bool:
            return True

    def from_url(*_args, **_kwargs) -> FakeRedis:
        nonlocal attempts
        attempts += 1
        return FakeRedis(available=attempts > 1)

    monkeypatch.setattr(redis, "Redis", SimpleNamespace(from_url=from_url))
    limiter = RateLimiter(redis_retry_seconds=5)

    assert limiter.check("first", 2, 10) == (True, 0)
    now[0] += 1
    assert limiter.check("second", 2, 10) == (True, 0)
    assert attempts == 1

    now[0] += 5
    assert limiter.check("third", 2, 10) == (True, 0)
    assert attempts == 2
