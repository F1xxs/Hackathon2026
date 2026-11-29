import re

from fastapi.testclient import TestClient

from tests.helpers import enroll, login_as


def test_auth_lifecycle_and_public_role_rejection(client: TestClient) -> None:
    payload = {
        "email": "student@example.edu",
        "password": "correct-password-123",
        "display_name": "Student",
    }
    assert (
        client.post(
            "/api/auth/register",
            json={**payload, "role": "teacher"},
            headers={"Origin": "http://testserver"},
        ).status_code
        == 422
    )
    response = client.post(
        "/api/auth/register", json=payload, headers={"Origin": "http://testserver"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["user"]["role"] == "student"
    assert "password" not in response.text
    assert client.get("/api/auth/me").status_code == 401
    login = client.post(
        "/api/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["session"]["csrf_token"]
    assert "httponly" in login.headers["set-cookie"].lower()
    assert client.get("/api/auth/me").json() == login.json()
    assert client.post("/api/auth/logout").status_code == 403
    assert (
        client.post(
            "/api/auth/logout",
            headers={"Origin": "http://testserver", "X-CSRF-Token": token},
        ).status_code
        == 204
    )
    assert client.get("/api/auth/me").status_code == 401


def test_all_protected_contract_operations_require_a_session(client) -> None:
    schema = client.app.openapi()
    for path, methods in schema["paths"].items():
        if not path.startswith(
            ("/api/auth", "/api/subjects", "/api/chats")
        ) or path in ("/api/auth/login", "/api/auth/register"):
            continue
        for method in methods:
            if method not in ("get", "post"):
                continue
            url = re.sub(r"\{[^}]+\}", "unknown", path)
            result = client.request(
                method,
                url,
                json={} if method == "post" else None,
                params={"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"},
            )
            assert result.status_code == 401, (method, path, result.text)
            assert result.json()["error"]["code"] == "unauthenticated"
            assert result.headers["cache-control"] == "no-store"


def test_password_whitespace_is_significant(client):
    body = {
        "email": "spaces@example.edu",
        "password": "  password-123  ",
        "display_name": "  Alex  ",
    }
    assert (
        client.post(
            "/api/auth/register", json=body, headers={"Origin": "http://testserver"}
        ).status_code
        == 201
    )
    trimmed = client.post(
        "/api/auth/login",
        json={"email": body["email"], "password": body["password"].strip()},
        headers={"Origin": "http://testserver"},
    )
    assert trimmed.status_code == 401
    good = client.post(
        "/api/auth/login",
        json={"email": body["email"], "password": body["password"]},
        headers={"Origin": "http://testserver"},
    )
    assert good.status_code == 200
    assert good.json()["user"]["display_name"] == "Alex"


def test_mutation_rejects_an_untrusted_origin(client):
    user = login_as(client)
    enroll(client, user)
    assert (
        client.post(
            "/api/subjects/sub_math/chats",
            json={},
            headers={"Origin": "https://evil.example"},
        ).status_code
        == 403
    )


def test_expired_session_is_rejected(client):
    login_as(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute("UPDATE app_sessions SET expires_at=now()-interval '1 second'")
    assert client.get("/api/auth/me").status_code == 401


def test_login_rate_limit_is_enforced(client):
    login_as(client)
    client.app.state.settings.auth_rate_limit = 1
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "bad@example.edu", "password": "incorrect-password"},
        ).status_code
        == 429
    )
