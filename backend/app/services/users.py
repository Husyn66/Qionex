from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import User


class TelegramUserLike(Protocol):
    id: int
    first_name: str
    last_name: str | None
    username: str | None
    language_code: str | None
    is_premium: bool | None


def utcnow() -> datetime:
    return datetime.now(UTC)


async def upsert_user(session: AsyncSession, tg: TelegramUserLike, photo_url: str | None = None) -> User:
    values = {
        "id": tg.id,
        "first_name": (tg.first_name or "")[:128],
        "last_name": (tg.last_name or None),
        "username": tg.username,
        "language_code": tg.language_code,
        "is_premium": bool(getattr(tg, "is_premium", False)),
        "last_seen_at": utcnow(),
        "is_admin": tg.id in settings.admin_ids,
    }
    if photo_url:
        values["photo_url"] = photo_url
    update_values = {k: v for k, v in values.items() if k != "id"}
    if tg.id not in settings.admin_ids:
        update_values.pop("is_admin")  # keep admins promoted manually via DB/admin panel
    stmt = insert(User).values(**values).on_conflict_do_update(index_elements=[User.id], set_=update_values)
    await session.execute(stmt)
    await session.commit()
    user = await session.get(User, tg.id, populate_existing=True)
    assert user is not None
    return user


async def get_user(session: AsyncSession, user_id: int) -> User | None:
    return await session.get(User, user_id)


async def find_user(session: AsyncSession, query: str) -> User | None:
    query = query.strip().lstrip("@")
    if query.lstrip("-").isdigit():
        return await session.get(User, int(query))
    return (await session.execute(select(User).where(User.username.ilike(query)))).scalar_one_or_none()


def is_sandboxed(user: User) -> bool:
    """Newcomer restrictions: first N hours AND first N messages in the community."""
    if user.is_admin or user.is_verified:
        return False
    joined = user.joined_group_at or user.created_at
    if joined is None:
        return True
    young = utcnow() - joined < timedelta(hours=settings.sandbox_hours)
    few_messages = user.group_messages_count < settings.sandbox_messages
    return young or few_messages
