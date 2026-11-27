from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://shortener:shortener@localhost:5432/shortener"
    redis_url: str = "redis://localhost:6379/0"

    # Auth. Override SECRET_KEY in any real deployment.
    secret_key: str = "change-me-in-production-please-use-32+chars"
    access_token_minutes: int = 60

    # Caching. Set CACHE_ENABLED=false to benchmark the DB-only path.
    cache_enabled: bool = True
    cache_ttl_seconds: int = 3600

    # Rate limit for link creation, per user, per minute.
    rate_limit_per_minute: int = 20

    base_url: str = "http://localhost:8000"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
