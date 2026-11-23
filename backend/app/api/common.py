from __future__ import annotations

from datetime import UTC, datetime

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import City, Country, User
from app.models.enums import ModerationStatus


async def paginate(session: AsyncSession, stmt: Select, offset: int, limit: int) -> tuple[list, int]:
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(stmt.offset(offset).limit(limit))).scalars().unique().all()
    return list(rows), int(total)


def can_view(obj, user: User) -> bool:
    return obj.status == ModerationStatus.APPROVED or user.is_admin or getattr(obj, "owner_id", None) == user.id


async def get_visible_or_404(session: AsyncSession, model, object_id: int, user: User):
    obj = await session.get(model, object_id)
    if obj is None or not can_view(obj, user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Не найдено")
    return obj


async def get_owned_or_404(session: AsyncSession, model, object_id: int, user: User):
    obj = await session.get(model, object_id)
    if obj is None or (obj.owner_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Не найдено")
    return obj


async def track_view(session: AsyncSession, redis: Redis, model, obj, user: User) -> None:
    if obj.owner_id == user.id:
        return
    key = f"view:{model.__tablename__}:{obj.id}:{user.id}:{datetime.now(UTC):%Y%m%d}"
    if await redis.set(key, 1, ex=86400, nx=True):
        await session.execute(update(model).where(model.id == obj.id).values(views=model.views + 1))
        await session.commit()


async def validate_geo(session: AsyncSession, country_id: int, city_id: int | None) -> None:
    country = await session.get(Country, country_id)
    if country is None or not country.is_active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Неизвестная страна")
    if city_id is not None:
        city = await session.get(City, city_id)
        if city is None or city.country_id != country_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Город не относится к выбранной стране")


def validate_photo(url: str | None) -> None:
    from app.services.media import load_local_image

    if url and load_local_image(url) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Фото не найдено, загрузите его заново")


async def submit_for_moderation(session: AsyncSession, redis: Redis, engine, obj):
    """Persist a new/edited object as pending and run the AI moderation pipeline."""
    from app.schemas import SubmitResult
    from app.services.content_moderation import moderate_object

    obj.status = ModerationStatus.PENDING
    if hasattr(obj, "moderation_attempts"):
        obj.moderation_attempts = 0
    session.add(obj)
    await session.flush()
    await moderate_object(session, redis, engine, obj, notify=False)
    return SubmitResult(
        id=obj.id,
        status=obj.status,
        reason=getattr(obj, "moderation_reason", None),
        categories=list(getattr(obj, "moderation_categories", []) or []),
    )
