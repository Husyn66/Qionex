from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas import ORM, UserPublic


class ModerationEventOut(ORM):
    id: int
    user: UserPublic | None
    chat_id: int | None
    message_id: int | None
    object_type: str | None
    object_id: int | None
    source: str
    decision: str
    action: str
    categories: list[str]
    score: float
    reason: str | None
    content_excerpt: str | None
    details: dict
    resolution: str | None
    reviewed_by: int | None
    created_at: datetime


class ResolveIn(BaseModel):
    resolution: Literal["confirmed", "false_positive"]


class SanctionOut(ORM):
    id: int
    user: UserPublic
    type: str
    reason: str
    until: datetime | None
    issued_by: int | None
    created_at: datetime


class QueueItem(BaseModel):
    object_type: str
    object_id: int
    status: str
    title: str
    text: str
    photo_url: str | None
    categories: list[str]
    reason: str | None
    owner: UserPublic
    created_at: datetime


class DecisionIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class CountryIn(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{2}$")]
    name_ru: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]
    name_en: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]
    name_tk: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]
    flag: Annotated[str, StringConstraints(strip_whitespace=True, max_length=8)] = "🏳"
    is_active: bool = True
    is_origin: bool = False
    sort_order: int = Field(default=100, ge=0, le=10000)


class CountryPatch(BaseModel):
    name_ru: str | None = None
    name_en: str | None = None
    name_tk: str | None = None
    flag: str | None = None
    is_active: bool | None = None
    is_origin: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)


class CityIn(BaseModel):
    name_ru: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]
    name_en: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]
    name_tk: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]
    sort_order: int = Field(default=100, ge=0, le=10000)


class CityPatch(BaseModel):
    name_ru: str | None = None
    name_en: str | None = None
    name_tk: str | None = None
    is_active: bool | None = None
    sort_order: int | None = None


class AdminCountryOut(ORM):
    id: int
    code: str
    name_ru: str
    name_en: str
    name_tk: str
    flag: str
    is_active: bool
    is_origin: bool
    sort_order: int
    cities: list[AdminCityOut] = []


class AdminCityOut(ORM):
    id: int
    country_id: int
    name_ru: str
    name_en: str
    name_tk: str
    is_active: bool
    sort_order: int


AdminCountryOut.model_rebuild()


class StatsOut(BaseModel):
    users_total: int
    users_new_7d: int
    verified_users: int
    listings_by_status: dict[str, int]
    trips_by_status: dict[str, int]
    services_by_status: dict[str, int]
    events_24h: int
    events_by_category_7d: dict[str, int]
    active_sanctions: int
    review_queue: int
    retry_queue: int
    ai_enabled: bool


class AdminUserOut(ORM):
    id: int
    username: str | None
    first_name: str
    last_name: str | None
    karma: int
    warnings: int
    is_verified: bool
    is_admin: bool
    is_banned: bool
    muted_until: datetime | None
    group_messages_count: int
    created_at: datetime
