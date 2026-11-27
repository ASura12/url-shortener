"""Redis cache for the redirect hot path.

Every function degrades gracefully: if Redis is down, the app keeps serving
redirects from PostgreSQL instead of failing.
"""
import json
import logging
import time
from datetime import datetime

import redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger("shortener.cache")

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_timeout=0.5,
            socket_connect_timeout=0.5,
        )
    return _client


def _key(code: str) -> str:
    return f"url:{code}"


def cache_get(r, code: str) -> dict | None:
    if not settings.cache_enabled:
        return None
    try:
        raw = r.get(_key(code))
    except RedisError:
        logger.warning("redis unavailable on get; falling back to database")
        return None
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def cache_set(r, code: str, link_id: int, url: str, expires_at: datetime | None) -> None:
    if not settings.cache_enabled:
        return
    ttl = settings.cache_ttl_seconds
    exp_ts = None
    if expires_at is not None:
        exp_ts = expires_at.timestamp()
        ttl = min(ttl, int(exp_ts - time.time()))
    if ttl <= 0:
        return
    try:
        r.set(_key(code), json.dumps({"id": link_id, "url": url, "exp": exp_ts}), ex=ttl)
    except RedisError:
        logger.warning("redis unavailable on set; skipping cache")


def cache_delete(r, code: str) -> None:
    try:
        r.delete(_key(code))
    except RedisError:
        logger.warning("redis unavailable on delete")
