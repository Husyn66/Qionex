from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import or_, select

from app.api.common import (
    get_owned_or_404,
    get_visible_or_404,
    paginate,
    submit_for_moderation,
    track_view,
    validate_geo,
    validate_photo,
)
from app.api.deps import DB, CurrentUser, EngineDep, RedisDep, rate_limit
from app.models import Listing
from app.models.enums import ListingKind, ModerationStatus
from app.schemas import ListingIn, ListingOut, Page, SubmitResult

router = APIRouter(prefix="/listings", tags=["listings"])


@router.get("", response_model=Page[ListingOut])
async def list_listings(
    session: DB,
    _: CurrentUser,
    kind: Annotated[list[ListingKind] | None, Query()] = None,
    country_id: int | None = None,
    city_id: int | None = None,
    price_min: Annotated[int | None, Query(ge=0)] = None,
    price_max: Annotated[int | None, Query(ge=0)] = None,
    currency: Annotated[str | None, Query(max_length=3)] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    now = datetime.now(UTC)
    stmt = select(Listing).where(
        Listing.status == ModerationStatus.APPROVED, or_(Listing.expires_at.is_(None), Listing.expires_at > now)
    )
    if kind:
        stmt = stmt.where(Listing.kind.in_([k.value for k in kind]))
    if country_id:
        stmt = stmt.where(Listing.country_id == country_id)
    if city_id:
        stmt = stmt.where(Listing.city_id == city_id)
    if currency:
        stmt = stmt.where(Listing.currency == currency.upper())
    # price ranges overlap with the requested range
    if price_min is not None:
        stmt = stmt.where(
            or_(Listing.price_max >= price_min, Listing.price_max.is_(None) & (Listing.price_min >= price_min))
        )
    if price_max is not None:
        stmt = stmt.where(
            or_(Listing.price_min <= price_max, Listing.price_min.is_(None) & (Listing.price_max <= price_max))
        )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Listing.title.ilike(like), Listing.description.ilike(like)))
    stmt = stmt.order_by(Listing.published_at.desc().nulls_last(), Listing.id.desc())
    items, total = await paginate(session, stmt, offset, limit)
    return Page[ListingOut](items=items, total=total, offset=offset, limit=limit)


@router.get("/{listing_id}", response_model=ListingOut)
async def get_listing(listing_id: int, session: DB, redis: RedisDep, user: CurrentUser):
    listing = await get_visible_or_404(session, Listing, listing_id, user)
    await track_view(session, redis, Listing, listing, user)
    return listing


@router.post(
    "", response_model=SubmitResult, status_code=status.HTTP_201_CREATED, dependencies=[rate_limit("create", 10, 3600)]
)
async def create_listing(payload: ListingIn, session: DB, redis: RedisDep, engine: EngineDep, user: CurrentUser):
    await validate_geo(session, payload.country_id, payload.city_id)
    validate_photo(payload.photo_url)
    data = payload.model_dump()
    if data.get("contact"):
        data["contact"] = data["contact"].lstrip("@")
    elif user.username:
        data["contact"] = user.username
    listing = Listing(owner_id=user.id, **data)
    return await submit_for_moderation(session, redis, engine, listing)


@router.put("/{listing_id}", response_model=SubmitResult, dependencies=[rate_limit("create", 10, 3600)])
async def update_listing(
    listing_id: int, payload: ListingIn, session: DB, redis: RedisDep, engine: EngineDep, user: CurrentUser
):
    listing = await get_owned_or_404(session, Listing, listing_id, user)
    await validate_geo(session, payload.country_id, payload.city_id)
    validate_photo(payload.photo_url)
    data = payload.model_dump()
    if data.get("contact"):
        data["contact"] = data["contact"].lstrip("@")
    for key, value in data.items():
        setattr(listing, key, value)
    return await submit_for_moderation(session, redis, engine, listing)


@router.delete("/{listing_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_listing(listing_id: int, session: DB, user: CurrentUser):
    listing = await get_owned_or_404(session, Listing, listing_id, user)
    listing.status = ModerationStatus.ARCHIVED
    await session.commit()
