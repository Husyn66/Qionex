from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.common import paginate
from app.api.deps import DB, AdminUser, RedisDep
from app.config import settings
from app.models import (
    City,
    Country,
    Listing,
    ModerationEvent,
    Review,
    ServiceProvider,
    Trip,
    User,
)
from app.models.enums import ModerationStatus
from app.schemas import Page
from app.schemas.admin import (
    AdminCityOut,
    AdminCountryOut,
    AdminUserOut,
    CityIn,
    CityPatch,
    CountryIn,
    CountryPatch,
    DecisionIn,
    ModerationEventOut,
    QueueItem,
    ResolveIn,
    SanctionOut,
    StatsOut,
)
from app.services import notifier
from app.services.content_moderation import QUEUE_KEY, admin_decide
from app.services.digest import build_digest, publish_digest
from app.services.objects import (
    OBJECT_MODELS,
    object_owner_id,
    object_photo,
    object_text,
    object_title,
)
from app.services.sanctions import active_sanctions, revoke_all

router = APIRouter(prefix="/admin", tags=["admin"])


async def _count_by_status(session, model) -> dict[str, int]:
    rows = await session.execute(select(model.status, func.count()).group_by(model.status))
    return {s: c for s, c in rows.all()}


@router.get("/stats", response_model=StatsOut)
async def stats(session: DB, redis: RedisDep, _: AdminUser):
    now = datetime.now(UTC)
    users_total = (await session.execute(select(func.count(User.id)))).scalar_one()
    users_new = (
        await session.execute(select(func.count(User.id)).where(User.created_at >= now - timedelta(days=7)))
    ).scalar_one()
    verified = (await session.execute(select(func.count(User.id)).where(User.is_verified.is_(True)))).scalar_one()
    events_24h = (
        await session.execute(
            select(func.count(ModerationEvent.id)).where(ModerationEvent.created_at >= now - timedelta(days=1))
        )
    ).scalar_one()
    cat_rows = await session.execute(
        select(func.unnest(ModerationEvent.categories).label("c"), func.count())
        .where(ModerationEvent.created_at >= now - timedelta(days=7))
        .group_by("c")
    )
    listings = await _count_by_status(session, Listing)
    trips = await _count_by_status(session, Trip)
    services = await _count_by_status(session, ServiceProvider)
    review_queue = (
        sum(d.get(ModerationStatus.NEEDS_REVIEW, 0) for d in (listings, trips, services))
        + (
            await session.execute(select(func.count(Review.id)).where(Review.status == ModerationStatus.NEEDS_REVIEW))
        ).scalar_one()
    )
    return StatsOut(
        users_total=users_total,
        users_new_7d=users_new,
        verified_users=verified,
        listings_by_status=listings,
        trips_by_status=trips,
        services_by_status=services,
        events_24h=events_24h,
        events_by_category_7d={c: n for c, n in cat_rows.all()},
        active_sanctions=len(await active_sanctions(session, limit=10_000)),
        review_queue=review_queue,
        retry_queue=await redis.zcard(QUEUE_KEY),
        ai_enabled=settings.ai_enabled,
    )


# ---------------------------------------------------------------- AI filter triggers
@router.get("/events", response_model=Page[ModerationEventOut])
async def events(
    session: DB,
    _: AdminUser,
    decision: str | None = None,
    category: str | None = None,
    source: str | None = None,
    unresolved: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
):
    stmt = select(ModerationEvent).order_by(ModerationEvent.created_at.desc())
    if decision:
        stmt = stmt.where(ModerationEvent.decision == decision)
    if category:
        stmt = stmt.where(ModerationEvent.categories.any(category))
    if source:
        stmt = stmt.where(ModerationEvent.source == source)
    if unresolved:
        stmt = stmt.where(ModerationEvent.resolution.is_(None))
    items, total = await paginate(session, stmt, offset, limit)
    return Page[ModerationEventOut](items=items, total=total, offset=offset, limit=limit)


@router.post("/events/{event_id}/resolve", response_model=ModerationEventOut)
async def resolve_event(event_id: int, payload: ResolveIn, session: DB, admin: AdminUser):
    event = await session.get(ModerationEvent, event_id)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Событие не найдено")
    event.resolution = payload.resolution
    event.reviewed_by = admin.id
    event.reviewed_at = datetime.now(UTC)
    await session.commit()
    if payload.resolution == "false_positive" and event.user_id and settings.community_chat_id:
        user = await session.get(User, event.user_id)
        if user:
            await revoke_all(notifier.get_bot(), session, user, settings.community_chat_id, admin.id)
    await session.refresh(event)
    return event


# ---------------------------------------------------------------- manual approval queue
@router.get("/queue", response_model=list[QueueItem])
async def queue(session: DB, _: AdminUser, include_pending: bool = True):
    statuses = [ModerationStatus.NEEDS_REVIEW] + ([ModerationStatus.PENDING] if include_pending else [])
    items: list[QueueItem] = []
    for object_type, model in OBJECT_MODELS.items():
        rows = (
            (
                await session.execute(
                    select(model).where(model.status.in_(statuses)).order_by(model.created_at).limit(100)
                )
            )
            .scalars()
            .unique()
        )
        for obj in rows:
            owner = await session.get(User, object_owner_id(obj))
            items.append(
                QueueItem(
                    object_type=object_type,
                    object_id=obj.id,
                    status=obj.status,
                    title=object_title(obj),
                    text=object_text(obj),
                    photo_url=object_photo(obj),
                    categories=list(getattr(obj, "moderation_categories", []) or []),
                    reason=getattr(obj, "moderation_reason", None),
                    owner=owner,
                    created_at=obj.created_at,
                )
            )
    items.sort(key=lambda i: i.created_at)
    return items


@router.post("/queue/{object_type}/{object_id}/{action}", status_code=status.HTTP_204_NO_CONTENT)
async def decide(object_type: str, object_id: int, action: str, payload: DecisionIn, session: DB, admin: AdminUser):
    model = OBJECT_MODELS.get(object_type)
    if model is None or action not in ("approve", "reject"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown object/action")
    obj = await session.get(model, object_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Не найдено")
    await admin_decide(session, obj, approve=action == "approve", admin_id=admin.id, reason=payload.reason)


# ---------------------------------------------------------------- users & sanctions
@router.get("/sanctions", response_model=list[SanctionOut])
async def sanctions(session: DB, _: AdminUser):
    return await active_sanctions(session)


@router.get("/users", response_model=Page[AdminUserOut])
async def users(
    session: DB,
    _: AdminUser,
    q: Annotated[str | None, Query(max_length=64)] = None,
    banned: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
):
    stmt = select(User).order_by(User.created_at.desc())
    if q:
        q = q.strip().lstrip("@")
        conds = [User.username.ilike(f"%{q}%"), User.first_name.ilike(f"%{q}%")]
        if q.isdigit():
            conds.append(User.id == int(q))
        stmt = stmt.where(or_(*conds))
    if banned is not None:
        stmt = stmt.where(User.is_banned.is_(banned))
    items, total = await paginate(session, stmt, offset, limit)
    return Page[AdminUserOut](items=items, total=total, offset=offset, limit=limit)


@router.post("/users/{user_id}/unban", response_model=AdminUserOut)
async def unban(user_id: int, session: DB, admin: AdminUser):
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пользователь не найден")
    if not settings.community_chat_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "COMMUNITY_CHAT_ID не настроен")
    await revoke_all(notifier.get_bot(), session, user, settings.community_chat_id, admin.id)
    await notifier.send_admin_log(
        f"♻️ {notifier.user_link(admin.id, admin.display_name)} снял(а) санкции с "
        f"{notifier.user_link(user.id, user.display_name)} (через Mini App)"
    )
    await session.refresh(user)
    return user


@router.post("/users/{user_id}/verify", response_model=AdminUserOut)
async def toggle_verify(user_id: int, session: DB, _: AdminUser):
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пользователь не найден")
    user.is_verified = not user.is_verified
    await session.commit()
    await session.refresh(user)
    return user


@router.post("/services/{service_id}/verify", status_code=status.HTTP_204_NO_CONTENT)
async def toggle_service_verify(service_id: int, session: DB, _: AdminUser):
    provider = await session.get(ServiceProvider, service_id)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Не найдено")
    provider.is_verified = not provider.is_verified
    await session.commit()


# ---------------------------------------------------------------- countries & cities
@router.get("/countries", response_model=list[AdminCountryOut])
async def all_countries(session: DB, _: AdminUser):
    rows = await session.execute(select(Country).order_by(Country.sort_order, Country.name_ru))
    return list(rows.scalars().unique())


@router.post("/countries", response_model=AdminCountryOut, status_code=status.HTTP_201_CREATED)
async def add_country(payload: CountryIn, session: DB, _: AdminUser):
    country = Country(**payload.model_dump())
    session.add(country)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Страна с таким кодом уже есть") from exc
    await session.refresh(country, ["cities"])
    return country


@router.patch("/countries/{country_id}", response_model=AdminCountryOut)
async def patch_country(country_id: int, payload: CountryPatch, session: DB, _: AdminUser):
    country = await session.get(Country, country_id)
    if country is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Страна не найдена")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(country, key, value)
    await session.commit()
    await session.refresh(country, ["cities"])
    return country


@router.post("/countries/{country_id}/cities", response_model=AdminCityOut, status_code=status.HTTP_201_CREATED)
async def add_city(country_id: int, payload: CityIn, session: DB, _: AdminUser):
    if await session.get(Country, country_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Страна не найдена")
    city = City(country_id=country_id, **payload.model_dump())
    session.add(city)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Такой город уже есть") from exc
    return city


@router.patch("/cities/{city_id}", response_model=AdminCityOut)
async def patch_city(city_id: int, payload: CityPatch, session: DB, _: AdminUser):
    city = await session.get(City, city_id)
    if city is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Город не найден")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(city, key, value)
    await session.commit()
    return city


# ---------------------------------------------------------------- digest
@router.get("/digest/preview")
async def digest_preview(session: DB, _: AdminUser):
    return {"messages": await build_digest(session)}


@router.post("/digest/publish")
async def digest_publish(session: DB, redis: RedisDep, _: AdminUser):
    sent = await publish_digest(notifier.get_bot(), session, redis, force=True)
    return {"sent": sent}
