import json
from datetime import timedelta

import redis as redis_lib

from app.cache import get_redis
from app.models import Link
from app.utils import utcnow


def test_redirects_to_target(client, make_link):
    link = make_link("https://example.com/target")
    resp = client.get(f"/{link['code']}")
    assert resp.status_code == 302
    assert resp.headers["location"] == "https://example.com/target"
    assert resp.headers["cache-control"] == "no-store"


def test_unknown_code_is_404(client):
    assert client.get("/doesnotexist").status_code == 404


def test_expired_link_is_410(client, session_factory, make_link):
    link = make_link(expires_in_days=1)
    with session_factory() as s:
        row = s.query(Link).filter_by(code=link["code"]).one()
        row.expires_at = utcnow() - timedelta(minutes=1)
        s.commit()
    assert client.get(f"/{link['code']}").status_code == 410


def test_first_hit_populates_cache(client, redis_client, make_link):
    link = make_link("https://example.com/cached")
    assert redis_client.get(f"url:{link['code']}") is None
    client.get(f"/{link['code']}")
    cached = json.loads(redis_client.get(f"url:{link['code']}"))
    assert cached["url"] == "https://example.com/cached"


def test_second_hit_is_served_from_cache_without_database(client, session_factory, make_link):
    link = make_link("https://example.com/fast")
    client.get(f"/{link['code']}")  # warms the cache

    # Remove the row entirely: only the cache can answer now.
    with session_factory() as s:
        s.query(Link).filter_by(code=link["code"]).delete()
        s.commit()

    resp = client.get(f"/{link['code']}")
    assert resp.status_code == 302
    assert resp.headers["location"] == "https://example.com/fast"


def test_delete_invalidates_cache(client, auth_headers, redis_client, make_link):
    link = make_link()
    client.get(f"/{link['code']}")
    assert redis_client.get(f"url:{link['code']}") is not None
    client.delete(f"/links/{link['code']}", headers=auth_headers)
    assert redis_client.get(f"url:{link['code']}") is None
    assert client.get(f"/{link['code']}").status_code == 404


def test_cached_entry_past_expiry_is_410(client, redis_client, make_link):
    link = make_link("https://example.com/x")
    entry = {"id": 1, "url": "https://example.com/x", "exp": (utcnow() - timedelta(seconds=5)).timestamp()}
    redis_client.set(f"url:{link['code']}", json.dumps(entry))
    assert client.get(f"/{link['code']}").status_code == 410
    assert redis_client.get(f"url:{link['code']}") is None


class BrokenRedis:
    """Every call fails, like a Redis outage."""

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise redis_lib.ConnectionError("redis is down")

        return fail


def test_redirect_still_works_when_redis_is_down(app, client, make_link):
    link = make_link("https://example.com/resilient")
    app.dependency_overrides[get_redis] = lambda: BrokenRedis()
    resp = client.get(f"/{link['code']}")
    assert resp.status_code == 302
    assert resp.headers["location"] == "https://example.com/resilient"


def test_health_reports_degraded_when_redis_is_down(app, client):
    app.dependency_overrides[get_redis] = lambda: BrokenRedis()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "degraded", "database": "ok", "cache": "down"}


def test_health_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
