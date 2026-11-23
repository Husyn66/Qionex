"""Registry of moderated objects coming from the Mini App + their text for the AI."""

from __future__ import annotations

from app.models import Listing, Review, ServiceProvider, Trip
from app.models.enums import DealObject

ModeratedObject = Listing | Trip | ServiceProvider | Review

OBJECT_MODELS: dict[str, type] = {
    "listing": Listing,
    "trip": Trip,
    "service": ServiceProvider,
    "review": Review,
}

OBJECT_TITLES_RU = {"listing": "Объявление", "trip": "Поездка", "service": "Карточка услуги", "review": "Отзыв"}

DEAL_MODELS: dict[str, type] = {DealObject.LISTING: Listing, DealObject.TRIP: Trip, DealObject.SERVICE: ServiceProvider}


def object_type_of(obj: object) -> str:
    for key, model in OBJECT_MODELS.items():
        if isinstance(obj, model):
            return key
    raise TypeError(f"unsupported object {obj!r}")


def object_text(obj: ModeratedObject) -> str:
    if isinstance(obj, Listing):
        attrs = "; ".join(f"{k}: {v}" for k, v in (obj.attributes or {}).items() if v not in (None, "", []))
        parts = [obj.title, obj.description, attrs, obj.contact or ""]
    elif isinstance(obj, Trip):
        parts = [obj.note, obj.reward_note or ""]
    elif isinstance(obj, ServiceProvider):
        parts = [obj.name, obj.description, obj.address or "", obj.website or "", obj.telegram_username or ""]
    else:
        parts = [obj.text]
    return "\n".join(p for p in parts if p)


def object_photo(obj: ModeratedObject) -> str | None:
    return getattr(obj, "photo_url", None)


def object_owner_id(obj: ModeratedObject) -> int:
    return obj.author_id if isinstance(obj, Review) else obj.owner_id


def object_title(obj: ModeratedObject) -> str:
    if isinstance(obj, Listing):
        return obj.title
    if isinstance(obj, ServiceProvider):
        return obj.name
    if isinstance(obj, Trip):
        return f"Поездка #{obj.id} ({obj.departure_date:%d.%m.%Y})"
    return f"Отзыв #{obj.id}"
