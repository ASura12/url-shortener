import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.cache import get_redis
from app.database import SessionLocal, get_db, init_db
from app.routers import auth, links, redirect

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Simple bootstrap. For schema changes in production, use Alembic migrations instead.
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="URL Shortener", version="1.0.0", lifespan=lifespan)
    app.state.session_factory = SessionLocal

    app.include_router(auth.router)
    app.include_router(links.router)

    @app.get("/health", tags=["health"])
    def health(db: Session = Depends(get_db), r=Depends(get_redis)):
        checks = {"database": "ok", "cache": "ok"}
        try:
            db.execute(text("SELECT 1"))
        except Exception:
            checks["database"] = "down"
        try:
            r.ping()
        except Exception:
            checks["cache"] = "down"

        if checks["database"] == "down":
            status, code = "down", 503
        elif checks["cache"] == "down":
            status, code = "degraded", 200  # redirects still work from the database
        else:
            status, code = "ok", 200
        return JSONResponse(status_code=code, content={"status": status, **checks})

    # Must be registered last: "/{code}" would otherwise shadow the routes above.
    app.include_router(redirect.router)
    return app


app = create_app()
