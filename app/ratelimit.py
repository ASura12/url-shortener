import logging
import time

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger("shortener.ratelimit")

WINDOW_SECONDS = 60


def enforce_rate_limit(r, user_id: int) -> None:
    """Fixed-window limiter: at most N link creations per user per minute.

    Fails open if Redis is unavailable (a cache outage should not block users),
    and logs a warning so the outage is visible.
    """
    window = int(time.time() // WINDOW_SECONDS)
    key = f"rl:{user_id}:{window}"
    try:
        count = r.incr(key)
        if count == 1:
            r.expire(key, WINDOW_SECONDS + 5)
    except RedisError:
        logger.warning("redis unavailable; rate limit not enforced")
        return
    if count > settings.rate_limit_per_minute:
        retry_after = WINDOW_SECONDS - int(time.time() % WINDOW_SECONDS)
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
