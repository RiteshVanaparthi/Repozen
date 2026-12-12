import re
from types import SimpleNamespace

from conftest import csrf_headers, register
from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_register_login_me_logout(client: TestClient) -> None:
    data = register(client)
    assert data["user"]["email"] == "dev@example.com"
    assert len(data["workspaces"]) == 1
    assert data["workspaces"][0]["role"] == "owner"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200

    logout = client.post("/api/v1/auth/logout", headers=csrf_headers(client))
    assert logout.status_code == 200

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 401

    client.cookies.clear()
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "dev@example.com", "password": "CorrectHorseBattery9"},
    )
    assert login.status_code == 200, login.text


def test_csrf_required_for_mutation(client: TestClient) -> None:
    register(client)
    response = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "wrong"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_duplicate_email_rejected(client: TestClient) -> None:
    register(client)
    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "dev@example.com", "password": "CorrectHorseBattery9", "name": "Dup"},
    )
    assert response.status_code == 409


def test_password_reset_sends_link_without_returning_token(
    client: TestClient, monkeypatch
) -> None:
    from repozen.api import auth as auth_api

    register(client, email="mail-reset@example.com", name="Mail Reset")
    sent: list[dict[str, str]] = []
    monkeypatch.setattr(
        auth_api,
        "get_settings",
        lambda: SimpleNamespace(
            email_configured=True,
            expose_tokens=False,
            public_web_url="https://repozen.example.com",
        ),
    )
    monkeypatch.setattr(
        auth_api,
        "queue_transactional_email",
        lambda _db, **kwargs: sent.append(kwargs),
    )

    response = client.post(
        "/api/v1/auth/password-reset/request", json={"email": "mail-reset@example.com"}
    )

    assert response.status_code == 202
    assert "reset_token" not in response.json()
    assert "reset_url" not in response.json()
    assert sent[0]["to"] == "mail-reset@example.com"
    token = re.search(r"token=([A-Za-z0-9_-]+)", sent[0]["body"])
    assert token is not None
    assert client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token.group(1), "password": "NewMailPassword123!"},
    ).status_code == 200
