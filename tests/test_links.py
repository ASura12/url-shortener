from tests.conftest import register
from app.config import settings


def test_create_link_generates_code(make_link):
    link = make_link("https://example.com/a")
    assert len(link["code"]) == 7
    assert link["short_url"].endswith("/" + link["code"])
    assert link["target_url"] == "https://example.com/a"
    assert link["is_active"] is True
    assert link["expires_at"] is None


def test_create_link_with_custom_alias(make_link):
    link = make_link(alias="my-link_1")
    assert link["code"] == "my-link_1"


def test_duplicate_alias_conflicts(client, auth_headers, make_link):
    make_link(alias="taken")
    resp = client.post("/links", json={"url": "https://example.org", "alias": "taken"}, headers=auth_headers)
    assert resp.status_code == 409


def test_reserved_alias_rejected(client, auth_headers):
    resp = client.post("/links", json={"url": "https://example.org", "alias": "health"}, headers=auth_headers)
    assert resp.status_code == 400


def test_invalid_alias_rejected(client, auth_headers):
    resp = client.post("/links", json={"url": "https://example.org", "alias": "no spaces!"}, headers=auth_headers)
    assert resp.status_code == 422


def test_non_http_urls_rejected(client, auth_headers):
    for bad in ["javascript:alert(1)", "ftp://example.com/file", "not a url"]:
        resp = client.post("/links", json={"url": bad}, headers=auth_headers)
        assert resp.status_code == 422, bad


def test_expiry_is_set(make_link):
    link = make_link(expires_in_days=7)
    assert link["expires_at"] is not None


def test_expires_in_days_validated(client, auth_headers):
    resp = client.post("/links", json={"url": "https://example.org", "expires_in_days": 0}, headers=auth_headers)
    assert resp.status_code == 422


def test_create_requires_auth(client):
    resp = client.post("/links", json={"url": "https://example.org"})
    assert resp.status_code in (401, 403)


def test_list_is_paginated_and_scoped_to_owner(client, auth_headers, make_link):
    for i in range(5):
        make_link(f"https://example.com/{i}")
    other = register(client, "other@example.com")
    make_link("https://other.example.com", headers=other)

    page1 = client.get("/links?page=1&page_size=2", headers=auth_headers).json()
    page3 = client.get("/links?page=3&page_size=2", headers=auth_headers).json()
    assert page1["total"] == 5
    assert len(page1["items"]) == 2
    assert len(page3["items"]) == 1
    assert all("other.example.com" not in item["target_url"] for item in page1["items"])


def test_list_rejects_oversized_page(client, auth_headers):
    assert client.get("/links?page_size=101", headers=auth_headers).status_code == 422


def test_rate_limit_blocks_after_threshold(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 3)
    for _ in range(3):
        assert client.post("/links", json={"url": "https://example.com"}, headers=auth_headers).status_code == 201
    blocked = client.post("/links", json={"url": "https://example.com"}, headers=auth_headers)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_rate_limit_is_per_user(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)
    other = register(client, "other@example.com")
    assert client.post("/links", json={"url": "https://a.example.com"}, headers=auth_headers).status_code == 201
    assert client.post("/links", json={"url": "https://a.example.com"}, headers=auth_headers).status_code == 429
    assert client.post("/links", json={"url": "https://b.example.com"}, headers=other).status_code == 201


def test_delete_link_deactivates_it(client, auth_headers, make_link):
    link = make_link()
    assert client.delete(f"/links/{link['code']}", headers=auth_headers).status_code == 204
    assert client.get(f"/{link['code']}").status_code == 404


def test_cannot_delete_someone_elses_link(client, make_link):
    link = make_link()
    other = register(client, "other@example.com")
    assert client.delete(f"/links/{link['code']}", headers=other).status_code == 404
