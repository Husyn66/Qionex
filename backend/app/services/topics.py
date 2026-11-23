"""Forum (supergroup with Topics) management: one topic per country + common sections."""

from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Country, ForumTopic
from app.models.enums import TopicKind

log = logging.getLogger(__name__)

# key, title, icon color (Telegram allows a fixed palette)
SECTIONS: list[tuple[str, str, int]] = [
    ("rules", "📜 Правила и навигация", 0x6FB9F0),
    ("general", "💬 Общий чат", 0x6FB9F0),
    ("jobs", "💼 Работа", 0xFFD67E),
    ("housing", "🏠 Жильё", 0x8EEE98),
    ("trips", "✈️ Попутчики и посылки", 0xCB86DB),
    ("services", "🛠 Услуги и бизнес", 0xFF93B2),
    ("docs", "📑 Документы и визы", 0xFB6F5F),
    ("digest", "🎪 Ярмарка недели", 0xFFD67E),
]
READ_ONLY_KEYS = {"rules", "digest"}


async def topic_by_thread(session: AsyncSession, chat_id: int, thread_id: int | None) -> ForumTopic | None:
    if not thread_id:
        return None
    return (
        await session.execute(
            select(ForumTopic).where(ForumTopic.chat_id == chat_id, ForumTopic.thread_id == thread_id)
        )
    ).scalar_one_or_none()


async def topic_by_key(session: AsyncSession, chat_id: int, key: str) -> ForumTopic | None:
    return (
        await session.execute(select(ForumTopic).where(ForumTopic.chat_id == chat_id, ForumTopic.key == key))
    ).scalar_one_or_none()


async def ensure_topics(bot: Bot, session: AsyncSession, chat_id: int) -> list[str]:
    """Create missing topics. Idempotent. Returns titles of created topics."""
    existing = {
        t.key for t in (await session.execute(select(ForumTopic).where(ForumTopic.chat_id == chat_id))).scalars()
    }
    wanted: list[tuple[str, str, int, str, int | None]] = [
        (key, title, color, TopicKind.SECTION, None) for key, title, color in SECTIONS
    ]
    countries = (
        await session.execute(
            select(Country)
            .where(Country.is_active.is_(True), Country.is_origin.is_(False))
            .order_by(Country.sort_order)
        )
    ).scalars()
    for country in countries:
        wanted.append(
            (f"country:{country.code}", f"{country.flag} {country.name_ru}", 0x6FB9F0, TopicKind.COUNTRY, country.id)
        )

    created: list[str] = []
    for key, title, color, kind, country_id in wanted:
        if key in existing:
            continue
        try:
            topic = await bot.create_forum_topic(chat_id, title[:128], icon_color=color)
        except TelegramAPIError as exc:
            log.warning("cannot create topic %s: %s", title, exc)
            continue
        session.add(
            ForumTopic(
                chat_id=chat_id,
                thread_id=topic.message_thread_id,
                key=key,
                kind=kind,
                title=title,
                country_id=country_id,
            )
        )
        await session.commit()
        created.append(title)
    return created
