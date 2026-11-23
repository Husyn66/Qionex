"""Weekly "Fair day" digest: top moderated Mini App items of the week grouped by country."""

from __future__ import annotations

import html
import logging
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Country, Listing, ServiceProvider, Trip
from app.models.enums import ListingKind, ModerationStatus, TripStatus
from app.services import notifier
from app.services.links import miniapp_link
from app.services.topics import topic_by_key

log = logging.getLogger(__name__)

KIND_ICONS = {
    ListingKind.JOB_VACANCY: "💼",
    ListingKind.JOB_RESUME: "🙋",
    ListingKind.HOUSING_OFFER: "🏠",
    ListingKind.HOUSING_REQUEST: "🔑",
}
PERIOD_RU = {"month": "/мес", "hour": "/час", "day": "/день", "week": "/нед", "once": ""}
MONTHS_RU = [
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
]
MAX_MESSAGE = 3800


def _score(views: int, owner_karma: int, verified: bool) -> float:
    return views + min(owner_karma, 50) * 2 + (15 if verified else 0)


def _price(item: Listing) -> str:
    if item.price_min is None and item.price_max is None:
        return ""
    if item.price_min and item.price_max and item.price_min != item.price_max:
        value = f"{item.price_min:,}–{item.price_max:,}".replace(",", " ")
    else:
        value = f"{(item.price_min or item.price_max):,}".replace(",", " ")
    return f" · {value} {item.currency}{PERIOD_RU.get(item.price_period, '')}"


def _period_title(start: datetime, end: datetime) -> str:
    if start.month == end.month:
        return f"{start.day}–{end.day} {MONTHS_RU[end.month - 1]}"
    return f"{start.day} {MONTHS_RU[start.month - 1]} – {end.day} {MONTHS_RU[end.month - 1]}"


async def build_digest(session: AsyncSession, now: datetime | None = None) -> list[str]:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=7)
    per_country: dict[int, list[tuple[float, str]]] = defaultdict(list)

    listings = (
        (
            await session.execute(
                select(Listing).where(Listing.status == ModerationStatus.APPROVED, Listing.published_at >= since)
            )
        )
        .scalars()
        .unique()
    )
    for item in listings:
        city = f" — {html.escape(item.city.name_ru)}" if item.city else ""
        line = (
            f'{KIND_ICONS.get(item.kind, "📌")} <a href="{miniapp_link(f"listing_{item.id}")}">'
            f"{html.escape(item.title)}</a>{city}{_price(item)}"
        )
        per_country[item.country_id].append((_score(item.views, item.owner.karma, item.owner.is_verified), line))

    trips = (
        (
            await session.execute(
                select(Trip).where(
                    Trip.status == ModerationStatus.APPROVED,
                    Trip.trip_status == TripStatus.ACTIVE,
                    Trip.published_at >= since,
                    Trip.departure_date >= now.date(),
                )
            )
        )
        .scalars()
        .unique()
    )
    for trip in trips:
        origin = trip.from_city.name_ru if trip.from_city else trip.from_country.name_ru
        dest = trip.to_city.name_ru if trip.to_city else trip.to_country.name_ru
        line = (
            f'✈️ <a href="{miniapp_link(f"trip_{trip.id}")}">{html.escape(origin)} → {html.escape(dest)}</a>'
            f" · {trip.departure_date:%d.%m}"
        )
        per_country[trip.from_country_id].append(
            (_score(trip.views, trip.owner.karma, trip.owner.is_verified) + 5, line)
        )

    services = (
        (
            await session.execute(
                select(ServiceProvider).where(
                    ServiceProvider.status == ModerationStatus.APPROVED, ServiceProvider.published_at >= since
                )
            )
        )
        .scalars()
        .unique()
    )
    for prov in services:
        stars = f" · ⭐️ {prov.rating_avg:.1f}" if prov.rating_count else ""
        line = f'🛠 <a href="{miniapp_link(f"service_{prov.id}")}">{html.escape(prov.name)}</a>{stars}'
        per_country[prov.country_id].append((_score(prov.views, prov.owner.karma, prov.is_verified), line))

    if not per_country:
        return []

    countries = {
        c.id: c for c in (await session.execute(select(Country).where(Country.id.in_(per_country.keys())))).scalars()
    }
    header = (
        f"🎪 <b>Ярмарка недели · {_period_title(since, now)}</b>\nЛучшие объявления земляков, прошедшие модерацию.\n"
    )
    blocks: list[str] = []
    for country_id in sorted(per_country, key=lambda cid: (countries[cid].sort_order, countries[cid].name_ru)):
        country = countries[country_id]
        top = sorted(per_country[country_id], key=lambda x: x[0], reverse=True)[: settings.digest_top_per_country]
        blocks.append(f"\n{country.flag} <b>{html.escape(country.name_ru)}</b>\n" + "\n".join(line for _, line in top))
    footer = f'\n\n📲 <a href="{miniapp_link()}">Открыть все объявления в приложении</a>'

    messages: list[str] = []
    current = header
    for block in blocks:
        if len(current) + len(block) > MAX_MESSAGE:
            messages.append(current)
            current = ""
        current += block
    messages.append(current + footer)
    return messages


async def publish_digest(bot: Bot, session: AsyncSession, redis: Redis, *, force: bool = False) -> int:
    """Publish the digest. Guarded by a weekly Redis lock so restarts don't double-post."""
    now = datetime.now(UTC)
    lock_key = f"digest:published:{now:%G-W%V}"
    if not force and not await redis.set(lock_key, now.isoformat(), ex=6 * 86400, nx=True):
        log.info("digest already published this week")
        return 0
    chat_id = settings.digest_chat_id or settings.community_chat_id
    thread_id = settings.digest_thread_id or None
    if not thread_id and chat_id == settings.community_chat_id and chat_id:
        topic = await topic_by_key(session, chat_id, "digest")
        thread_id = topic.thread_id if topic else None
    if not chat_id:
        log.warning("digest chat is not configured")
        return 0
    messages = await build_digest(session, now)
    if not messages:
        messages = [
            "🎪 <b>Ярмарка недели</b>\nНа этой неделе новых объявлений не было — добавьте своё в приложении!\n"
            f'📲 <a href="{miniapp_link()}">Открыть приложение</a>'
        ]
    sent = 0
    for text in messages:
        try:
            await bot.send_message(chat_id, text, message_thread_id=thread_id)
            sent += 1
        except TelegramAPIError as exc:
            log.error("digest send failed: %s", exc)
            await notifier.send_admin_log(f"⚠️ Не удалось опубликовать дайджест: {html.escape(str(exc))}", bot=bot)
            if not force:
                await redis.delete(lock_key)
            break
    return sent
