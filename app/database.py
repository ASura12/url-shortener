from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

# Per worker: up to 30 connections. With 2 workers that is 60, under Postgres' default
# max_connections of 100. Fail fast (10s) rather than queue requests for 30s.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    **({} if settings.database_url.startswith("sqlite") else {"pool_size": 10, "max_overflow": 20, "pool_timeout": 10}),
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


# Arbitrary constant identifying "schema bootstrap" for PostgreSQL advisory locks.
_SCHEMA_LOCK_ID = 727_001


def init_db(bind=None) -> None:
    """Create tables if missing. Safe to call from several workers at once.

    With multiple uvicorn workers, every worker runs this at startup. Without a
    lock they race: all see "no tables" and all try CREATE TABLE, and one crashes.
    A transaction-level advisory lock makes the workers take turns; whoever goes
    second sees the tables already exist and does nothing.
    """
    bind = bind or engine
    with bind.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _SCHEMA_LOCK_ID})
        Base.metadata.create_all(bind=conn)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
