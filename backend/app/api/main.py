"""FastAPI application: REST API for the Telegram Mini App."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.routers import admin, deals, listings, me, meta, services, trips, uploads
from app.config import settings
from app.core.logging import setup_logging
from app.core.redis import redis
from app.db.session import engine as db_engine
from app.moderation import ModerationEngine
from app.services import notifier


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    Path(settings.media_dir).mkdir(parents=True, exist_ok=True)
    app.state.moderation_engine = ModerationEngine(settings, redis)
    yield
    if notifier._bot is not None:
        await notifier._bot.session.close()
    await redis.aclose()
    await db_engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Diaspora Super-App API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.is_dev else None,
        openapi_url="/api/openapi.json" if settings.is_dev else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    for router in (
        meta.router,
        me.router,
        services.router,
        listings.router,
        trips.router,
        deals.router,
        uploads.router,
        admin.router,
    ):
        app.include_router(router, prefix="/api")

    Path(settings.media_dir).mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=settings.media_dir), name="media")

    @app.get("/health", include_in_schema=False)
    async def health():
        async with db_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        await redis.ping()
        return {"status": "ok", "ai": settings.ai_enabled}

    return app


app = create_app()
