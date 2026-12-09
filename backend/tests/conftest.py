"""Pytest fixtures and test configuration.

The suite runs on SQLite with the inline job runner. PostgreSQL/Redis
integration checks are marked separately and run in CI via containers.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

TEST_DIR = Path(tempfile.mkdtemp(prefix="repozen-tests-"))
os.environ["REPOZEN_ENVIRONMENT"] = "test"
os.environ["REPOZEN_DATABASE_URL"] = f"sqlite:///{(TEST_DIR / 'test.db').as_posix()}"
os.environ["REPOZEN_DATA_DIR"] = str(TEST_DIR / "data")
os.environ["REPOZEN_AUTO_CREATE_SCHEMA"] = "true"
os.environ["REPOZEN_RATE_LIMIT_ENABLED"] = "false"
os.environ["REPOZEN_JOB_QUEUE"] = "inline"
os.environ["REPOZEN_OSV_ENABLED"] = "false"
os.environ["REPOZEN_OUTDATED_CHECK_ENABLED"] = "false"
os.environ["REPOZEN_EXPOSE_AUTH_TOKENS"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from repozen import models  # noqa: E402,F401
from repozen.db import Base, init_engine  # noqa: E402
from repozen.main import create_app  # noqa: E402


@pytest.fixture()
def client() -> Iterator[TestClient]:
    engine = init_engine(force=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(create_app()) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)


def csrf_headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("repozen_csrf")
    assert token, "CSRF cookie not set"
    return {"X-CSRF-Token": token}


def register(
    client: TestClient,
    email: str = "dev@example.com",
    password: str = "CorrectHorseBattery9",  # noqa: S107 - test fixture only
    name: str = "Dev User",
) -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "name": name},
    )
    assert response.status_code == 201, response.text
    client.headers.update(csrf_headers(client))
    return response.json()


def synthetic_github_token() -> str:
    """Build a scanner-shaped value at runtime without committing token-like text."""
    return "gh" + "p_" + ("a" * 40)


def synthetic_aws_access_key() -> str:
    """Build a scanner-shaped value at runtime without committing key-like text."""
    return "AKIA" + ("1" * 16)


@pytest.fixture()
def auth_client(client: TestClient) -> tuple[TestClient, dict]:
    data = register(client)
    return client, data


def workspace_id(data: dict) -> str:
    return data["workspaces"][0]["id"]
