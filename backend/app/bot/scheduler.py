"""APScheduler jobs: weekly digest, moderation retry queues, sandbox/mute housekeeping."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from redis.asyncio import Redis
from sqlalchemy import update

from app.bot.handlers.group import process_chat_retry_queue
from app.config import settings
from app.db.session import SessionFactory
from app.models import Listing, Sanction
from app.models.enums import ModerationStatus
from app.moderation import ModerationEngine
from app.services.content_moderation import process_queue
from app.services.digest import publish_digest

log = logging.getLogger(__name__)


async def job_digest(bot: Bot, redis: Redis) -> None:
    async with SessionFactory() as session:
        sent = await publish_digest(bot, session, redis)
    log.info("weekly digest published: %s messages", sent)


async def job_retry_queues(bot: Bot, redis: Redis, engine: ModerationEngine) -> None:
    # Distributed lock so several bot replicas don't process the same items.
    if not await redis.set("lock:retry-queues", 1, ex=55, nx=True):
        return
    try:
        listings = await process_queue(SessionFactory, redis, engine)
        chat = await process_chat_retry_queue(bot, redis, engine)
        if listings or chat:
            log.info("retry queues processed: content=%s chat=%s", listings, chat)
    finally:
        await redis.delete("lock:retry-queues")


async def job_housekeeping() -> None:
    now = datetime.now(UTC)
    async with SessionFactory() as session:
        await session.execute(
            update(Sanction)
            .where(Sanction.active.is_(True), Sanction.until.is_not(None), Sanction.until < now)
            .values(active=False)
        )
        await session.execute(
            update(Listing)
            .where(Listing.status == ModerationStatus.APPROVED, Listing.expires_at < now)
            .values(status=ModerationStatus.ARCHIVED)
        )
        await session.commit()


def create_scheduler(bot: Bot, redis: Redis, engine: ModerationEngine) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone=settings.timezone)
    scheduler.add_job(
        job_digest,
        CronTrigger(
            day_of_week=settings.digest_day_of_week,
            hour=settings.digest_hour,
            minute=settings.digest_minute,
            timezone=settings.timezone,
        ),
        kwargs={"bot": bot, "redis": redis},
        id="weekly-digest",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        job_retry_queues,
        "interval",
        seconds=30,
        kwargs={"bot": bot, "redis": redis, "engine": engine},
        id="retry-queues",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(job_housekeeping, "interval", minutes=15, id="housekeeping", max_instances=1, coalesce=True)
    return scheduler
