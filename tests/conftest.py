import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cache import get_redis
from app.database import Base, get_db
from app.main import create_app


@pytest.fixture()
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture()
def redis_client():
    client = fakeredis.FakeRedis(decode_responses=True)
    yield client
    client.flushall()


@pytest.fixture()
def app(session_factory, redis_client):
    app = create_app()
    app.state.session_factory = session_factory

    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_redis] = lambda: redis_client
    return app


@pytest.fixture()
def client(app):
    # Not used as a context manager on purpose: that would run the lifespan
    # and try to create tables on the real (Postgres) engine.
    return TestClient(app, follow_redirects=False)


def register(client, email="user@example.com", password="password123"):
    resp = client.post("/auth/register", json={"email": email, "password": password})
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture()
def auth_headers(client):
    return register(client)


@pytest.fixture()
def make_link(client, auth_headers):
    def _make(url="https://example.com/some/long/path", headers=None, **extra):
        resp = client.post("/links", json={"url": url, **extra}, headers=headers or auth_headers)
        assert resp.status_code == 201, resp.text
        return resp.json()

    return _make
