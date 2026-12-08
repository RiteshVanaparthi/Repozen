from fastapi.testclient import TestClient

from conftest import csrf_headers, register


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
