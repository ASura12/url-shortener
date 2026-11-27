import re
import secrets
import string
from datetime import datetime, timezone

BASE62 = string.ascii_letters + string.digits
ALIAS_PATTERN = r"^[A-Za-z0-9_-]{3,32}$"

# Paths the app itself serves; an alias with one of these names would be unreachable.
RESERVED_ALIASES = {"auth", "links", "health", "docs", "redoc", "openapi.json", "favicon.ico"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def generate_code(length: int = 7) -> str:
    return "".join(secrets.choice(BASE62) for _ in range(length))


def detect_device(user_agent: str | None) -> str:
    if not user_agent:
        return "unknown"
    ua = user_agent.lower()
    if re.search(r"bot|crawler|spider|curl|wget|python-requests|httpx", ua):
        return "bot"
    if "ipad" in ua or "tablet" in ua:
        return "tablet"
    if "mobi" in ua or "android" in ua or "iphone" in ua:
        return "mobile"
    return "desktop"


def detect_country(headers) -> str:
    """Country comes from a CDN/proxy header (e.g. Cloudflare's CF-IPCountry).

    Real GeoIP lookup would need a database such as MaxMind GeoLite2; unknown is 'XX'.
    """
    raw = headers.get("cf-ipcountry") or headers.get("x-country-code") or ""
    raw = raw.strip().upper()
    return raw if re.fullmatch(r"[A-Z]{2}", raw) else "XX"
