"""AI-moderation of Mini App content (listings, trips, services, reviews) + retry queue."""

from __future__ import annotations

import html
import logging
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Listing, ModerationEvent, Review, ServiceProvider
from app.models.enums import ModerationAction, ModerationStatus
from app.moderation import Context, Decision, ModerationEngine, ModerationInput, Verdict
from app.services import notifier
from app.services.media import load_local_image
from app.services.objects import (
    OBJECT_MODELS,
    OBJECT_TITLES_RU,
    ModeratedObject,
    object_owner_id,
    object_photo,
    object_text,
    object_title,
    object_type_of,
)

log = logging.getLogger(__name__)

QUEUE_KEY = "moderation:queue"
LISTING_TTL_DAYS = 45


def _apply_status(obj: ModeratedObject, status: ModerationStatus, verdict: Verdict | None, reason: str | None) -> None:
    obj.status = status
    if isinstance(obj, Review):
        return
    obj.moderation_reason = reason
    if verdict is not None:
        obj.moderation_categories = verdict.categories
        obj.moderation_score = verdict.score
    if status == ModerationStatus.APPROVED and obj.published_at is None:
        obj.published_at = datetime.now(UTC)
        if isinstance(obj, Listing) and obj.expires_at is None:
            obj.expires_at = obj.published_at + timedelta(days=LISTING_TTL_DAYS)


async def moderate_object(
    session: AsyncSession,
    redis: Redis,
    engine: ModerationEngine,
    obj: ModeratedObject,
    *,
    notify: bool = True,
) -> Verdict:
    """Run the full pipeline on an object and persist the outcome. Commits the session."""
    object_type = object_type_of(obj)
    images = [img for img in [load_local_image(object_photo(obj))] if img]
    data = ModerationInput(
        text=object_text(obj), images=images, context=Context.LISTING, strict=True, allow_links=False
    )
    verdict = await engine.check(data)

    if not isinstance(obj, Review):
        obj.moderation_attempts += 1

    if verdict.decision == Decision.ALLOW:
        _apply_status(obj, ModerationStatus.APPROVED, verdict, None)
        action = ModerationAction.NONE
    elif verdict.decision == Decision.BLOCK:
        _apply_status(obj, ModerationStatus.REJECTED, verdict, verdict.reason)
        action = ModerationAction.REJECTED
    elif verdict.decision == Decision.REVIEW:
        _apply_status(obj, ModerationStatus.NEEDS_REVIEW, verdict, verdict.reason)
        action = ModerationAction.HELD
    else:  # UNAVAILABLE -> keep pending, retry later; give up to manual review after N attempts
        attempts = getattr(obj, "moderation_attempts", settings.moderation_max_retries)
        if attempts >= settings.moderation_max_retries:
            _apply_status(obj, ModerationStatus.NEEDS_REVIEW, verdict, "AI недоступен — ручная проверка")
            action = ModerationAction.HELD
        else:
            _apply_status(obj, ModerationStatus.PENDING, verdict, None)
            action = ModerationAction.HELD

    event: ModerationEvent | None = None
    if verdict.decision != Decision.ALLOW:
        event = ModerationEvent(
            user_id=object_owner_id(obj),
            object_type=object_type,
            object_id=obj.id,
            source=verdict.source,
            decision=verdict.decision.value,
            action=action.value,
            categories=verdict.categories,
            score=verdict.score,
            reason=verdict.reason,
            content_excerpt=object_text(obj)[:2000],
            details={"matches": verdict.matches, **verdict.details},
        )
        session.add(event)
    await session.commit()

    if verdict.decision == Decision.UNAVAILABLE and obj.status == ModerationStatus.PENDING:
        await enqueue(redis, object_type, obj.id)
    if notify:
        await _notify(obj, object_type, verdict, event)
    return verdict


async def _notify(obj: ModeratedObject, object_type: str, verdict: Verdict, event: ModerationEvent | None) -> None:
    title = html.escape(object_title(obj))
    owner_id = object_owner_id(obj)
    kind = OBJECT_TITLES_RU[object_type]
    if obj.status == ModerationStatus.APPROVED:
        await notifier.send_dm(owner_id, f"✅ {kind} «{title}» прошло модерацию и опубликовано.")
    elif obj.status == ModerationStatus.REJECTED:
        await notifier.send_dm(
            owner_id,
            f"⛔️ {kind} «{title}» отклонено.\nПричина: {html.escape(verdict.reason)}\n"
            f"Категории: {notifier.categories_ru(verdict.categories)}",
        )
        await notifier.send_admin_log(
            f"⛔️ <b>Отклонено AI</b> · {kind} #{obj.id}\nАвтор: {notifier.user_link(owner_id, str(owner_id))}\n"
            f"Категории: {notifier.categories_ru(verdict.categories)} · score {verdict.score:.2f}\n"
            f"Источник: {verdict.source}\n\n<blockquote>{notifier.excerpt(object_text(obj))}</blockquote>",
            notifier.kb([[("✅ Всё же одобрить", f"q:approve:{object_type}:{obj.id}")]]),
        )
    elif obj.status == ModerationStatus.NEEDS_REVIEW:
        await notifier.send_dm(owner_id, f"🕵️ {kind} «{title}» отправлено на ручную проверку модератору.")
        await notifier.send_admin_log(
            f"🕵️ <b>Нужна ручная проверка</b> · {kind} #{obj.id}\n"
            f"Автор: {notifier.user_link(owner_id, str(owner_id))}\n"
            f"Категории: {notifier.categories_ru(verdict.categories)} · {html.escape(verdict.reason)}\n\n"
            f"<blockquote>{notifier.excerpt(object_text(obj))}</blockquote>",
            notifier.kb(
                [
                    [
                        ("✅ Одобрить", f"q:approve:{object_type}:{obj.id}"),
                        ("⛔️ Отклонить", f"q:reject:{object_type}:{obj.id}"),
                    ]
                ]
            ),
        )


async def admin_decide(
    session: AsyncSession, obj: ModeratedObject, *, approve: bool, admin_id: int, reason: str | None = None
) -> None:
    object_type = object_type_of(obj)
    status = ModerationStatus.APPROVED if approve else ModerationStatus.REJECTED
    _apply_status(obj, status, None, None if approve else (reason or "Отклонено модератором"))
    session.add(
        ModerationEvent(
            user_id=object_owner_id(obj),
            object_type=object_type,
            object_id=obj.id,
            source="admin",
            decision="allow" if approve else "block",
            action=ModerationAction.NONE if approve else ModerationAction.REJECTED,
            reason=reason or ("Одобрено модератором" if approve else "Отклонено модератором"),
            reviewed_by=admin_id,
            reviewed_at=datetime.now(UTC),
            resolution="approved" if approve else "rejected",
        )
    )
    if isinstance(obj, Review) and approve:
        await recalc_rating(session, obj.provider_id)
    await session.commit()
    kind = OBJECT_TITLES_RU[object_type]
    title = html.escape(object_title(obj))
    if approve:
        await notifier.send_dm(object_owner_id(obj), f"✅ {kind} «{title}» одобрено модератором и опубликовано.")
    else:
        await notifier.send_dm(
            object_owner_id(obj), f"⛔️ {kind} «{title}» отклонено модератором. {html.escape(reason or '')}"
        )


async def recalc_rating(session: AsyncSession, provider_id: int) -> None:
    from sqlalchemy import func, select

    avg, count = (
        await session.execute(
            select(func.coalesce(func.avg(Review.rating), 0), func.count(Review.id)).where(
                Review.provider_id == provider_id, Review.status == ModerationStatus.APPROVED
            )
        )
    ).one()
    provider = await session.get(ServiceProvider, provider_id)
    if provider:
        provider.rating_avg = round(float(avg), 2)
        provider.rating_count = int(count)


# ---------------------------------------------------------------- retry queue
async def enqueue(redis: Redis, object_type: str, object_id: int, delay_seconds: int = 30) -> None:
    due = datetime.now(UTC).timestamp() + delay_seconds
    await redis.zadd(QUEUE_KEY, {f"{object_type}:{object_id}": due})


async def process_queue(session_factory, redis: Redis, engine: ModerationEngine, batch: int = 20) -> int:
    """Re-run moderation for items whose AI check failed. Called periodically by the bot worker."""
    now = datetime.now(UTC).timestamp()
    items = await redis.zrangebyscore(QUEUE_KEY, 0, now, start=0, num=batch)
    processed = 0
    for item in items:
        if not await redis.zrem(QUEUE_KEY, item):
            continue  # another worker took it
        object_type, _, raw_id = item.partition(":")
        model = OBJECT_MODELS.get(object_type)
        if model is None or not raw_id.isdigit():
            continue
        async with session_factory() as session:
            obj = await session.get(model, int(raw_id))
            if obj is None or obj.status != ModerationStatus.PENDING:
                continue
            verdict = await moderate_object(session, redis, engine, obj)
            if verdict.decision == Decision.UNAVAILABLE and obj.status == ModerationStatus.PENDING:
                # exponential back-off: 30s, 60s, 120s ...
                await enqueue(redis, object_type, obj.id, delay_seconds=30 * 2 ** min(obj.moderation_attempts, 6))
        processed += 1
    return processed
