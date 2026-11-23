from enum import StrEnum


class ModerationStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"
    ARCHIVED = "archived"


class ListingKind(StrEnum):
    JOB_VACANCY = "job_vacancy"
    JOB_RESUME = "job_resume"
    HOUSING_OFFER = "housing_offer"
    HOUSING_REQUEST = "housing_request"


class ServiceCategory(StrEnum):
    LAWYER = "lawyer"
    TRANSLATOR = "translator"
    DOCUMENTS = "documents"
    MASTER = "master"
    DOCTOR = "doctor"
    LOGISTICS = "logistics"
    CAFE = "cafe"
    SHOP = "shop"
    EDUCATION = "education"
    FINANCE = "finance"
    BEAUTY = "beauty"
    AUTO = "auto"
    REALTY = "realty"
    OTHER = "other"


class ProviderKind(StrEnum):
    SPECIALIST = "specialist"
    COMPANY = "company"


class TripCarry(StrEnum):
    DOCUMENTS = "documents"
    PARCEL = "parcel"
    SMALL_ITEMS = "small_items"
    COMPANION = "companion"


class TripStatus(StrEnum):
    ACTIVE = "active"
    FULL = "full"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class SanctionType(StrEnum):
    WARN = "warn"
    MUTE = "mute"
    BAN = "ban"


class ModerationSource(StrEnum):
    PREFILTER = "prefilter"
    ANTISPAM = "antispam"
    SANDBOX = "sandbox"
    AI = "ai"
    ADMIN = "admin"


class ModerationAction(StrEnum):
    NONE = "none"
    DELETED = "deleted"
    WARNED = "warned"
    MUTED = "muted"
    BANNED = "banned"
    HELD = "held"
    REJECTED = "rejected"


class DealStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    DECLINED = "declined"


class DealObject(StrEnum):
    LISTING = "listing"
    TRIP = "trip"
    SERVICE = "service"


class KarmaReason(StrEnum):
    THANKS_REPLY = "thanks_reply"
    THANKS_REACTION = "thanks_reaction"
    DEAL = "deal"
    ADMIN = "admin"
    PENALTY = "penalty"


class TopicKind(StrEnum):
    COUNTRY = "country"
    SECTION = "section"
