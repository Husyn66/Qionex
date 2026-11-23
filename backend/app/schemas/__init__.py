from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models.enums import (
    ListingKind,
    ProviderKind,
    ServiceCategory,
    TripCarry,
    TripStatus,
)

Str = Annotated[str, StringConstraints(strip_whitespace=True)]
Username = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^@?[A-Za-z][A-Za-z0-9_]{3,31}$")]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- geo
class CityOut(ORM):
    id: int
    country_id: int
    name_ru: str
    name_en: str
    name_tk: str


class CountryOut(ORM):
    id: int
    code: str
    name_ru: str
    name_en: str
    name_tk: str
    flag: str
    is_origin: bool
    cities: list[CityOut] = []


class CountryShort(ORM):
    id: int
    code: str
    name_ru: str
    flag: str


class CityShort(ORM):
    id: int
    name_ru: str


# ---------------------------------------------------------------- users
class UserPublic(ORM):
    id: int
    username: str | None
    first_name: str
    last_name: str | None
    photo_url: str | None
    karma: int
    is_verified: bool
    country: CountryShort | None = None


class MeOut(UserPublic):
    language_code: str | None
    country_id: int | None
    city_id: int | None
    city: CityShort | None = None
    bio: str | None
    is_admin: bool
    warnings: int
    rules_accepted_at: datetime | None
    created_at: datetime
    sandbox: bool = False


class MeUpdate(BaseModel):
    country_id: int | None = None
    city_id: int | None = None
    bio: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


# ---------------------------------------------------------------- moderation info
class ModerationInfo(ORM):
    status: str
    moderation_reason: str | None = None
    moderation_categories: list[str] = []


# ---------------------------------------------------------------- services
class ServiceIn(BaseModel):
    kind: ProviderKind
    category: ServiceCategory
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=3000)]
    country_id: int
    city_id: int | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None
    telegram_username: Username | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9 ()-]{6,24}$")] | None = None
    website: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None
    languages: list[Annotated[str, StringConstraints(max_length=8)]] = Field(default_factory=list, max_length=6)
    photo_url: str | None = None

    @field_validator("telegram_username")
    @classmethod
    def _strip_at(cls, v: str | None) -> str | None:
        return v.lstrip("@") if v else v


class ServiceOut(ModerationInfo):
    id: int
    kind: str
    category: str
    name: str
    description: str
    country: CountryShort
    city: CityShort | None
    address: str | None
    telegram_username: str | None
    phone: str | None
    website: str | None
    languages: list[str]
    photo_url: str | None
    is_verified: bool
    rating_avg: Decimal
    rating_count: int
    views: int
    owner: UserPublic
    created_at: datetime


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)] = ""


class ReviewOut(ORM):
    id: int
    rating: int
    text: str
    status: str
    author: UserPublic
    created_at: datetime


class ServiceDetail(ServiceOut):
    reviews: list[ReviewOut] = []
    my_review: ReviewOut | None = None


# ---------------------------------------------------------------- listings (jobs / housing)
class ListingIn(BaseModel):
    kind: ListingKind
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=140)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=4000)]
    country_id: int
    city_id: int | None = None
    price_min: int | None = Field(default=None, ge=0, le=10_000_000)
    price_max: int | None = Field(default=None, ge=0, le=10_000_000)
    currency: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{3}$")] = "USD"
    price_period: Literal["month", "hour", "day", "week", "once"] = "month"
    attributes: dict[str, str | int | bool | None] = Field(default_factory=dict)
    contact: Username | None = None
    photo_url: str | None = None

    @model_validator(mode="after")
    def _check_price(self) -> ListingIn:
        if self.price_min is not None and self.price_max is not None and self.price_min > self.price_max:
            self.price_min, self.price_max = self.price_max, self.price_min
        if len(self.attributes) > 12:
            raise ValueError("too many attributes")
        for key, value in self.attributes.items():
            if len(key) > 32 or (isinstance(value, str) and len(value) > 200):
                raise ValueError("attribute is too long")
        return self


class ListingOut(ModerationInfo):
    id: int
    kind: str
    title: str
    description: str
    country: CountryShort
    city: CityShort | None
    price_min: int | None
    price_max: int | None
    currency: str
    price_period: str
    attributes: dict
    contact: str | None
    photo_url: str | None
    views: int
    owner: UserPublic
    published_at: datetime | None
    created_at: datetime


# ---------------------------------------------------------------- trips
class TripIn(BaseModel):
    from_country_id: int
    from_city_id: int | None = None
    to_country_id: int
    to_city_id: int | None = None
    departure_date: date
    flexible_days: int = Field(default=0, ge=0, le=14)
    carry: list[TripCarry] = Field(default_factory=list, max_length=4)
    capacity_kg: Decimal | None = Field(default=None, ge=0, le=100)
    reward_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)] = ""

    @model_validator(mode="after")
    def _check(self) -> TripIn:
        if self.departure_date < date.today():
            raise ValueError("departure date is in the past")
        if self.from_country_id == self.to_country_id and self.from_city_id == self.to_city_id:
            raise ValueError("origin and destination are the same")
        return self


class TripStatusIn(BaseModel):
    trip_status: TripStatus


class TripOut(ModerationInfo):
    id: int
    from_country: CountryShort
    from_city: CityShort | None
    to_country: CountryShort
    to_city: CityShort | None
    departure_date: date
    flexible_days: int
    carry: list[str]
    capacity_kg: Decimal | None
    reward_note: str | None
    note: str
    trip_status: str
    views: int
    owner: UserPublic
    created_at: datetime


# ---------------------------------------------------------------- deals
class DealIn(BaseModel):
    object_type: Literal["listing", "trip", "service"]
    object_id: int
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None


class DealOut(ORM):
    id: int
    object_type: str
    object_id: int
    status: str
    comment: str | None
    initiator: UserPublic
    counterparty: UserPublic
    created_at: datetime
    confirmed_at: datetime | None


# ---------------------------------------------------------------- misc
class Page[T](BaseModel):
    items: list[T]
    total: int
    offset: int
    limit: int


class SubmitResult(BaseModel):
    id: int
    status: str
    reason: str | None = None
    categories: list[str] = []


class UploadOut(BaseModel):
    url: str


class MyContent(BaseModel):
    listings: list[ListingOut]
    trips: list[TripOut]
    services: list[ServiceOut]
    deals: list[DealOut]
