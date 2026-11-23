"""Application settings loaded from environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split_csv(value: object) -> object:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- general ---
    environment: Literal["development", "production", "test"] = "production"
    log_level: str = "INFO"
    timezone: str = "Europe/Istanbul"
    public_base_url: str = "https://example.com"
    miniapp_url: str = "https://example.com"
    miniapp_short_name: str = "app"

    # --- telegram ---
    bot_token: str = Field(default="", repr=False)
    bot_username: str = ""
    bot_mode: Literal["polling", "webhook"] = "polling"
    webhook_path: str = "/tg/webhook"
    webhook_secret: str = Field(default="", repr=False)
    community_chat_id: int = 0
    admin_log_chat_id: int = 0
    digest_chat_id: int = 0
    digest_thread_id: int = 0
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    init_data_ttl_seconds: int = 86400

    # --- storage ---
    database_url: str = "postgresql+asyncpg://diaspora:diaspora@postgres:5432/diaspora"
    redis_url: str = "redis://redis:6379/0"
    media_dir: str = "/app/media"
    media_max_bytes: int = 8 * 1024 * 1024

    # --- AI moderation ---
    openai_api_key: str = Field(default="", repr=False)
    openai_base_url: str | None = None
    openai_moderation_model: str = "omni-moderation-latest"
    openai_classifier_model: str = "gpt-4o-mini"
    openai_timeout_seconds: float = 8.0
    moderation_block_threshold: float = 0.80
    moderation_review_threshold: float = 0.50
    moderation_cache_ttl_seconds: int = 3600
    moderation_max_retries: int = 5

    # --- community policy ---
    sandbox_hours: int = 24
    sandbox_messages: int = 3
    flood_max_messages: int = 6
    flood_window_seconds: int = 10
    mute_minutes_default: int = 60
    warnings_before_ban: int = 3
    karma_cooldown_hours: int = 12
    karma_daily_limit: int = 20
    verified_karma_threshold: int = 25
    allowed_link_domains: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["google.com", "maps.google.com", "goo.gl", "wikipedia.org"]
    )
    thanks_reaction_emojis: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["🙏", "❤", "👍", "🔥"])

    # --- digest ---
    digest_day_of_week: str = "fri"
    digest_hour: int = 18
    digest_minute: int = 0
    digest_top_per_country: int = 5

    # --- api ---
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["*"])
    dev_auth_bypass: bool = False

    @field_validator("admin_ids", "allowed_link_domains", "thanks_reaction_emojis", "cors_origins", mode="before")
    @classmethod
    def _csv(cls, value: object) -> object:
        return _split_csv(value)

    @field_validator("admin_ids", mode="after")
    @classmethod
    def _ints(cls, value: list) -> list[int]:
        return [int(v) for v in value]

    @property
    def is_dev(self) -> bool:
        return self.environment == "development"

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openai_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
