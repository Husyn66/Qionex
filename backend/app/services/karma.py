from __future__ import annotations

import logging

from redis.asyncio import Redis
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import KarmaEvent, User
from app.models.enums import KarmaReason
from app.moderation.normalize import normalize

log = logging.getLogger(__name__)

THANKS_WORDS = [
    "спасибо",
    "спс",
    "благодарю",
    "благодарствую",
    "сенкс",
    "рахмат",
    "рахмет",
    "сагбол",
    "сагбол",
    "sagbol",
    "sag bol",
    "sagboluň",
    "сагболуң",
    "миннетдар",
    "minnetdar",
    "thanks",
    "thank you",
    "thx",
    "tysm",
    "teşekkürler",
    "tesekkurler",
    "sagol",
    "sağol",
    "/thanks",
]
_THANKS_NORMALIZED = sorted({normalize(w) for w in THANKS_WORDS}, key=len, reverse=True)


def is_thanks(text: str | None) -> bool:
    if not text:
        return False
    norm = f" {normalize(text)} "
    if len(norm) > 200:  # long messages are answers, not thank-you notes
        return False
    return any(f" {w} " in norm or norm.strip().startswith(w) for w in _THANKS_NORMALIZED)


async def award(
    session: AsyncSession,
    redis: Redis,
    *,
    giver_id: int | None,
    receiver_id: int,
    amount: int,
    reason: KarmaReason,
    chat_id: int | None = None,
    message_id: int | None = None,
    enforce_limits: bool = True,
) -> int | None:
    """Give karma. Returns the receiver's new karma, or None if refused (limits / duplicate)."""
    if giver_id is not None and giver_id == receiver_id:
        return None
    if enforce_limits and giver_id is not None:
        pair_key = f"karma:pair:{giver_id}:{receiver_id}"
        if not await redis.set(pair_key, 1, ex=settings.karma_cooldown_hours * 3600, nx=True):
            return None
        day_key = f"karma:day:{giver_id}"
        given_today = await redis.incr(day_key)
        if given_today == 1:
            await redis.expire(day_key, 86400)
        if given_today > settings.karma_daily_limit:
            return None
    stmt = (
        insert(KarmaEvent)
        .values(
            giver_id=giver_id,
            receiver_id=receiver_id,
            amount=amount,
            reason=reason,
            chat_id=chat_id,
            message_id=message_id,
        )
        .on_conflict_do_nothing(constraint="uq_karma_events_once")
        .returning(KarmaEvent.id)
    )
    inserted = (await session.execute(stmt)).scalar_one_or_none()
    if inserted is None:
        await session.rollback()
        return None
    new_karma = (
        await session.execute(
            update(User).where(User.id == receiver_id).values(karma=User.karma + amount).returning(User.karma)
        )
    ).scalar_one_or_none()
    if new_karma is not None and new_karma >= settings.verified_karma_threshold:
        await session.execute(
            update(User)
            .where(User.id == receiver_id, User.warnings == 0, User.is_verified.is_(False))
            .values(is_verified=True)
        )
    await session.commit()
    return new_karma
