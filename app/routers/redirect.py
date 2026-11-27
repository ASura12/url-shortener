import logging
import time

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.cache import cache_delete, cache_get, cache_set, get_redis
from app.models import Click, Link
from app.utils import as_utc, detect_country, detect_device, utcnow

logger = logging.getLogger("shortener.redirect")

router = APIRouter(tags=["redirect"])


def record_click(session_factory, link_id: int, country: str, device: str, referrer: str | None) -> None:
    """Runs after the response is sent, in its own session, so it never slows the redirect."""
    try:
        with session_factory() as session:
            session.add(Click(link_id=link_id, country=country, device=device, referrer=referrer))
            session.commit()
    except Exception:
        logger.exception("failed to record click for link %s", link_id)


@router.get("/{code}")
def follow(
    code: str,
    request: Request,
    background: BackgroundTasks,
    r=Depends(get_redis),
):
    entry = cache_get(r, code)

    if entry is None:
        # Cache miss (or Redis down): one indexed lookup on links.code.
        # The session is opened and closed right here instead of via Depends(get_db):
        # a dependency session keeps its connection checked out until the request
        # (including the background click write) is finished, so each redirect would
        # hold two pool connections and the pool runs dry under load.
        with request.app.state.session_factory() as db:
            link = db.scalar(select(Link).where(Link.code == code))
            found = None
            if link is not None and link.is_active:
                found = (link.id, link.target_url, as_utc(link.expires_at))
        if found is None:
            raise HTTPException(status_code=404, detail="Link not found")
        link_id, target_url, expires_at = found
        if expires_at is not None and expires_at <= utcnow():
            raise HTTPException(status_code=410, detail="Link has expired")
        cache_set(r, code, link_id, target_url, expires_at)
        entry = {"id": link_id, "url": target_url}
    elif entry.get("exp") and entry["exp"] <= time.time():
        cache_delete(r, code)
        raise HTTPException(status_code=410, detail="Link has expired")

    referrer = (request.headers.get("referer") or "")[:255] or None
    background.add_task(
        record_click,
        request.app.state.session_factory,
        entry["id"],
        detect_country(request.headers),
        detect_device(request.headers.get("user-agent")),
        referrer,
    )
    # 302 + no-store so browsers come back to us each time and every click is counted.
    return RedirectResponse(entry["url"], status_code=302, headers={"Cache-Control": "no-store"})
