from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select

from app.api.common import validate_geo
from app.api.deps import DB, CurrentUser
from app.models import Deal, Listing, ServiceProvider, Trip, User
from app.models.enums import ModerationStatus
from app.schemas import (
    DealOut,
    ListingOut,
    MeOut,
    MeUpdate,
    MyContent,
    ServiceOut,
    TripOut,
    UserPublic,
)
from app.services.users import is_sandboxed

router = APIRouter(prefix="/me", tags=["me"])


def _me(user: User) -> MeOut:
    out = MeOut.model_validate(user)
    out.sandbox = is_sandboxed(user)
    return out


@router.get("", response_model=MeOut)
async def get_me(user: CurrentUser):
    return _me(user)


@router.patch("", response_model=MeOut)
async def update_me(payload: MeUpdate, user: CurrentUser, session: DB):
    data = payload.model_dump(exclude_unset=True)
    if "country_id" in data and data["country_id"] is not None:
        await validate_geo(session, data["country_id"], data.get("city_id"))
    elif data.get("city_id") is not None:
        await validate_geo(session, user.country_id or 0, data["city_id"])
    for key, value in data.items():
        setattr(user, key, value)
    if "country_id" in data and "city_id" not in data:
        user.city_id = None
    await session.commit()
    await session.refresh(user)
    return _me(user)


@router.post("/accept-rules", response_model=MeOut)
async def accept_rules(user: CurrentUser, session: DB):
    if user.rules_accepted_at is None:
        user.rules_accepted_at = datetime.now(UTC)
        await session.commit()
    return _me(user)


@router.get("/content", response_model=MyContent)
async def my_content(user: CurrentUser, session: DB):
    not_archived = lambda model: model.status != ModerationStatus.ARCHIVED  # noqa: E731
    listings = (
        (
            await session.execute(
                select(Listing)
                .where(Listing.owner_id == user.id, not_archived(Listing))
                .order_by(Listing.created_at.desc())
            )
        )
        .scalars()
        .unique()
        .all()
    )
    trips = (
        (
            await session.execute(
                select(Trip).where(Trip.owner_id == user.id, not_archived(Trip)).order_by(Trip.departure_date.desc())
            )
        )
        .scalars()
        .unique()
        .all()
    )
    services = (
        (
            await session.execute(
                select(ServiceProvider)
                .where(ServiceProvider.owner_id == user.id, not_archived(ServiceProvider))
                .order_by(ServiceProvider.created_at.desc())
            )
        )
        .scalars()
        .unique()
        .all()
    )
    deals = (
        (
            await session.execute(
                select(Deal)
                .where(or_(Deal.initiator_id == user.id, Deal.counterparty_id == user.id))
                .order_by(Deal.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .unique()
        .all()
    )
    return MyContent(
        listings=[ListingOut.model_validate(x) for x in listings],
        trips=[TripOut.model_validate(x) for x in trips],
        services=[ServiceOut.model_validate(x) for x in services],
        deals=[DealOut.model_validate(x) for x in deals],
    )


@router.get("/users/{user_id}", response_model=UserPublic, include_in_schema=True)
async def public_profile(user_id: int, session: DB, _: CurrentUser):
    target = await session.get(User, user_id)
    if target is None or target.is_banned:
        raise HTTPException(404, "Не найдено")
    return target
