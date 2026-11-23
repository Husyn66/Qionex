from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import ModerationStatus, TripStatus
from app.models.geo import City, Country
from app.models.user import User


class ModeratedMixin:
    status: Mapped[str] = mapped_column(String(16), default=ModerationStatus.PENDING, index=True)
    moderation_reason: Mapped[str | None] = mapped_column(Text)
    moderation_categories: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list, server_default="{}")
    moderation_score: Mapped[float | None] = mapped_column(Float)
    moderation_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    views: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class ServiceProvider(ModeratedMixin, TimestampMixin, Base):
    """A verified specialist or business in the community catalog."""

    __tablename__ = "service_providers"
    __table_args__ = (Index("ix_service_providers_geo", "country_id", "city_id", "category"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    category: Mapped[str] = mapped_column(String(24), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    country_id: Mapped[int] = mapped_column(ForeignKey("countries.id"))
    city_id: Mapped[int | None] = mapped_column(ForeignKey("cities.id"))
    address: Mapped[str | None] = mapped_column(String(255))
    telegram_username: Mapped[str | None] = mapped_column(String(64))
    phone: Mapped[str | None] = mapped_column(String(32))
    website: Mapped[str | None] = mapped_column(String(255))
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list, server_default="{}")
    photo_url: Mapped[str | None] = mapped_column(String(512))
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    rating_avg: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=0, server_default="0")
    rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    owner: Mapped[User] = relationship(lazy="joined")
    country: Mapped[Country] = relationship(lazy="joined")
    city: Mapped[City | None] = relationship(lazy="joined")


class Review(TimestampMixin, Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("provider_id", "author_id", name="uq_reviews_provider_author"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("service_providers.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default=ModerationStatus.PENDING)

    author: Mapped[User] = relationship(lazy="joined")


class Listing(ModeratedMixin, TimestampMixin, Base):
    """Job vacancies / resumes / housing offers / housing requests."""

    __tablename__ = "listings"
    __table_args__ = (Index("ix_listings_feed", "kind", "status", "country_id", "city_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(140))
    description: Mapped[str] = mapped_column(Text)
    country_id: Mapped[int] = mapped_column(ForeignKey("countries.id"))
    city_id: Mapped[int | None] = mapped_column(ForeignKey("cities.id"))
    price_min: Mapped[int | None] = mapped_column(Integer)
    price_max: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    price_period: Mapped[str] = mapped_column(String(8), default="month")
    attributes: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    contact: Mapped[str | None] = mapped_column(String(64))
    photo_url: Mapped[str | None] = mapped_column(String(512))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner: Mapped[User] = relationship(lazy="joined")
    country: Mapped[Country] = relationship(lazy="joined")
    city: Mapped[City | None] = relationship(lazy="joined")


class Trip(ModeratedMixin, TimestampMixin, Base):
    """A community member travelling between cities who can take documents/parcels."""

    __tablename__ = "trips"
    __table_args__ = (Index("ix_trips_route", "from_country_id", "to_country_id", "departure_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    from_country_id: Mapped[int] = mapped_column(ForeignKey("countries.id"))
    from_city_id: Mapped[int | None] = mapped_column(ForeignKey("cities.id"))
    to_country_id: Mapped[int] = mapped_column(ForeignKey("countries.id"))
    to_city_id: Mapped[int | None] = mapped_column(ForeignKey("cities.id"))
    departure_date: Mapped[date] = mapped_column(Date, index=True)
    flexible_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    carry: Mapped[list[str]] = mapped_column(ARRAY(String(16)), default=list, server_default="{}")
    capacity_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    reward_note: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str] = mapped_column(Text, default="")
    trip_status: Mapped[str] = mapped_column(String(16), default=TripStatus.ACTIVE, index=True)

    owner: Mapped[User] = relationship(lazy="joined")
    from_country: Mapped[Country] = relationship(foreign_keys=[from_country_id], lazy="joined")
    from_city: Mapped[City | None] = relationship(foreign_keys=[from_city_id], lazy="joined")
    to_country: Mapped[Country] = relationship(foreign_keys=[to_country_id], lazy="joined")
    to_city: Mapped[City | None] = relationship(foreign_keys=[to_city_id], lazy="joined")


class Deal(TimestampMixin, Base):
    """A deal between two members; confirmation by the counterparty awards karma."""

    __tablename__ = "deals"
    __table_args__ = (UniqueConstraint("initiator_id", "object_type", "object_id", name="uq_deals_initiator_object"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    initiator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    counterparty_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    object_type: Mapped[str] = mapped_column(String(16))
    object_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    comment: Mapped[str | None] = mapped_column(String(255))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    initiator: Mapped[User] = relationship(foreign_keys=[initiator_id], lazy="joined")
    counterparty: Mapped[User] = relationship(foreign_keys=[counterparty_id], lazy="joined")


class KarmaEvent(Base):
    __tablename__ = "karma_events"
    __table_args__ = (
        UniqueConstraint("giver_id", "receiver_id", "chat_id", "message_id", "reason", name="uq_karma_events_once"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    giver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    receiver_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(24))
    chat_id: Mapped[int | None] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
