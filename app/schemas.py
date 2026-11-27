from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, HttpUrl

from app.utils import ALIAS_PATTERN


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LinkCreate(BaseModel):
    url: HttpUrl
    alias: str | None = Field(default=None, pattern=ALIAS_PATTERN)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class LinkOut(BaseModel):
    code: str
    short_url: str
    target_url: str
    created_at: datetime
    expires_at: datetime | None
    is_active: bool
    clicks: int = 0


class LinkPage(BaseModel):
    items: list[LinkOut]
    total: int
    page: int
    page_size: int


class DailyClicks(BaseModel):
    date: str
    clicks: int


class StatsOut(BaseModel):
    code: str
    total_clicks: int
    by_country: dict[str, int]
    by_device: dict[str, int]
    last_7_days: list[DailyClicks]
