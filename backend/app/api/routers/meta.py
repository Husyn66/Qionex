from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB
from app.config import settings
from app.models import Country
from app.models.enums import ListingKind, ProviderKind, ServiceCategory, TripCarry
from app.schemas import CityOut, CountryOut

router = APIRouter(tags=["meta"])


@router.get("/countries", response_model=list[CountryOut])
async def countries(session: DB):
    rows = await session.execute(
        select(Country).where(Country.is_active.is_(True)).order_by(Country.sort_order, Country.name_ru)
    )
    result = []
    for c in rows.scalars():
        out = CountryOut.model_validate(c)
        out.cities = [CityOut.model_validate(city) for city in c.cities if city.is_active]
        result.append(out)
    return result


@router.get("/meta")
async def meta():
    return {
        "bot_username": settings.bot_username,
        "listing_kinds": [k.value for k in ListingKind],
        "service_categories": [c.value for c in ServiceCategory],
        "provider_kinds": [k.value for k in ProviderKind],
        "trip_carry": [c.value for c in TripCarry],
        "verified_karma_threshold": settings.verified_karma_threshold,
        "sandbox_hours": settings.sandbox_hours,
        "sandbox_messages": settings.sandbox_messages,
        "currencies": ["USD", "EUR", "TRY", "AED", "GBP", "KRW", "RUB", "PLN", "KZT", "TMT"],
    }
