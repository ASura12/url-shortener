from tests.conftest import register


def test_register_returns_token(client):
    resp = client.post("/auth/register", json={"email": "a@example.com", "password": "password123"})
    assert resp.status_code == 201
    assert resp.json()["token_type"] == "bearer"
    assert resp.json()["access_token"]


def test_register_duplicate_email_conflicts(client):
    register(client, "dup@example.com")
    resp = client.post("/auth/register", json={"email": "DUP@example.com", "password": "password123"})
    assert resp.status_code == 409


def test_register_rejects_short_password(client):
    resp = client.post("/auth/register", json={"email": "a@example.com", "password": "short"})
    assert resp.status_code == 422


def test_register_rejects_bad_email(client):
    resp = client.post("/auth/register", json={"email": "not-an-email", "password": "password123"})
    assert resp.status_code == 422


def test_login_success(client):
    register(client, "login@example.com", "password123")
    resp = client.post("/auth/login", json={"email": "login@example.com", "password": "password123"})
    assert resp.status_code == 200
    assert resp.json()["access_token"]


def test_login_wrong_password_and_unknown_user_look_identical(client):
    register(client, "login@example.com", "password123")
    wrong = client.post("/auth/login", json={"email": "login@example.com", "password": "nope-nope-nope"})
    unknown = client.post("/auth/login", json={"email": "ghost@example.com", "password": "password123"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_protected_route_requires_token(client):
    resp = client.get("/links")
    assert resp.status_code in (401, 403)


def test_protected_route_rejects_garbage_token(client):
    resp = client.get("/links", headers={"Authorization": "Bearer not.a.token"})
    assert resp.status_code == 401
