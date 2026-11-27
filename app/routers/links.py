from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cache import cache_delete, get_redis
from app.config import settings
from app.database import get_db
from app.models import Click, Link, User
from app.ratelimit import enforce_rate_limit
from app.schemas import DailyClicks, LinkCreate, LinkOut, LinkPage, StatsOut
from app.security import get_current_user
from app.utils import RESERVED_ALIASES, generate_code, utcnow

router = APIRouter(prefix="/links", tags=["links"])


def _to_out(link: Link, clicks: int = 0) -> LinkOut:
    return LinkOut(
        code=link.code,
        short_url=f"{settings.base_url.rstrip('/')}/{link.code}",
        target_url=link.target_url,
        created_at=link.created_at,
        expires_at=link.expires_at,
        is_active=link.is_active,
        clicks=clicks,
    )


def _owned_link(db: Session, code: str, user: User) -> Link:
    link = db.scalar(select(Link).where(Link.code == code, Link.owner_id == user.id))
    if link is None:
        raise HTTPException(status_code=404, detail="Link not found")
    return link


@router.post("", response_model=LinkOut, status_code=201)
def create_link(
    payload: LinkCreate,
    db: Session = Depends(get_db),
    r=Depends(get_redis),
    user: User = Depends(get_current_user),
):
    enforce_rate_limit(r, user.id)

    expires_at = utcnow() + timedelta(days=payload.expires_in_days) if payload.expires_in_days else None
    url = str(payload.url)

    if payload.alias:
        if payload.alias.lower() in RESERVED_ALIASES:
            raise HTTPException(status_code=400, detail="That alias is reserved")
        link = Link(code=payload.alias, target_url=url, owner_id=user.id, expires_at=expires_at)
        db.add(link)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(status_code=409, detail="Alias already taken")
        return _to_out(link)

    # Random codes: retry on the (rare) collision. The unique index is the source of truth.
    for _ in range(5):
        link = Link(code=generate_code(), target_url=url, owner_id=user.id, expires_at=expires_at)
        db.add(link)
        try:
            db.commit()
            return _to_out(link)
        except IntegrityError:
            db.rollback()
    raise HTTPException(status_code=500, detail="Could not allocate a short code")


@router.get("", response_model=LinkPage)
def list_links(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    total = db.scalar(select(func.count(Link.id)).where(Link.owner_id == user.id)) or 0
    rows = db.execute(
        select(Link, func.count(Click.id))
        .outerjoin(Click, Click.link_id == Link.id)
        .where(Link.owner_id == user.id)
        .group_by(Link.id)
        .order_by(Link.created_at.desc(), Link.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return LinkPage(
        items=[_to_out(link, clicks) for link, clicks in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{code}/stats", response_model=StatsOut)
def link_stats(code: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    link = _owned_link(db, code, user)

    total = db.scalar(select(func.count(Click.id)).where(Click.link_id == link.id)) or 0
    by_country = dict(
        db.execute(
            select(Click.country, func.count()).where(Click.link_id == link.id).group_by(Click.country)
        ).all()
    )
    by_device = dict(
        db.execute(
            select(Click.device, func.count()).where(Click.link_id == link.id).group_by(Click.device)
        ).all()
    )
    since = utcnow() - timedelta(days=7)
    day = func.date(Click.clicked_at)
    daily = db.execute(
        select(day, func.count())
        .where(Click.link_id == link.id, Click.clicked_at >= since)
        .group_by(day)
        .order_by(day)
    ).all()

    return StatsOut(
        code=link.code,
        total_clicks=total,
        by_country=by_country,
        by_device=by_device,
        last_7_days=[DailyClicks(date=str(d), clicks=c) for d, c in daily],
    )


@router.delete("/{code}", status_code=204)
def delete_link(
    code: str,
    db: Session = Depends(get_db),
    r=Depends(get_redis),
    user: User = Depends(get_current_user),
):
    link = _owned_link(db, code, user)
    link.is_active = False  # soft delete keeps click history and keeps the alias reserved
    db.commit()
    cache_delete(r, code)
