from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import and_, or_, select, true

from app.api.common import (
    get_owned_or_404,
    get_visible_or_404,
    paginate,
    submit_for_moderation,
    track_view,
    validate_geo,
)
from app.api.deps import DB, CurrentUser, EngineDep, RedisDep, rate_limit
from app.models import Trip
from app.models.enums import ModerationStatus, TripCarry, TripStatus
from app.schemas import Page, SubmitResult, TripIn, TripOut, TripStatusIn

router = APIRouter(prefix="/trips", tags=["trips"])


@router.get("", response_model=Page[TripOut])
async def list_trips(
    session: DB,
    _: CurrentUser,
    from_country_id: int | None = None,
    from_city_id: int | None = None,
    to_country_id: int | None = None,
    to_city_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    carry: TripCarry | None = None,
    both_directions: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    start = max(date_from or date.today(), date.today() - timedelta(days=1))
    stmt = select(Trip).where(
        Trip.status == ModerationStatus.APPROVED,
        Trip.trip_status.in_([TripStatus.ACTIVE, TripStatus.FULL]),
        Trip.departure_date >= start,
    )
    if date_to:
        stmt = stmt.where(Trip.departure_date <= date_to)

    def route(fc, fci, tc, tci):
        cond = []
        if fc:
            cond.append(Trip.from_country_id == fc)
        if fci:
            cond.append(Trip.from_city_id == fci)
        if tc:
            cond.append(Trip.to_country_id == tc)
        if tci:
            cond.append(Trip.to_city_id == tci)

        return and_(*cond) if cond else true()

    forward = route(from_country_id, from_city_id, to_country_id, to_city_id)
    if both_directions:
        stmt = stmt.where(or_(forward, route(to_country_id, to_city_id, from_country_id, from_city_id)))
    else:
        stmt = stmt.where(forward)
    if carry:
        stmt = stmt.where(Trip.carry.any(carry.value))
    stmt = stmt.order_by(Trip.departure_date.asc(), Trip.id.desc())
    items, total = await paginate(session, stmt, offset, limit)
    return Page[TripOut](items=items, total=total, offset=offset, limit=limit)


@router.get("/{trip_id}", response_model=TripOut)
async def get_trip(trip_id: int, session: DB, redis: RedisDep, user: CurrentUser):
    trip = await get_visible_or_404(session, Trip, trip_id, user)
    await track_view(session, redis, Trip, trip, user)
    return trip


@router.post(
    "", response_model=SubmitResult, status_code=status.HTTP_201_CREATED, dependencies=[rate_limit("create", 10, 3600)]
)
async def create_trip(payload: TripIn, session: DB, redis: RedisDep, engine: EngineDep, user: CurrentUser):
    await validate_geo(session, payload.from_country_id, payload.from_city_id)
    await validate_geo(session, payload.to_country_id, payload.to_city_id)
    data = payload.model_dump()
    data["carry"] = [c.value for c in payload.carry]
    trip = Trip(owner_id=user.id, **data)
    return await submit_for_moderation(session, redis, engine, trip)


@router.patch("/{trip_id}/status", response_model=TripOut)
async def set_trip_status(trip_id: int, payload: TripStatusIn, session: DB, user: CurrentUser):
    trip = await get_owned_or_404(session, Trip, trip_id, user)
    trip.trip_status = payload.trip_status
    await session.commit()
    await session.refresh(trip)
    return trip


@router.delete("/{trip_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_trip(trip_id: int, session: DB, user: CurrentUser):
    trip = await get_owned_or_404(session, Trip, trip_id, user)
    trip.status = ModerationStatus.ARCHIVED
    await session.commit()
