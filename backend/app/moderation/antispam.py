"""Redis based flood / duplicate / raid detection and generic rate limiting."""

from __future__ import annotations

import hashlib

from redis.asyncio import Redis

from app.moderation.normalize import normalize


async def hit_rate_limit(redis: Redis, key: str, limit: int, window_seconds: int) -> bool:
    """Increment a fixed-window counter. Returns True when the limit is exceeded."""
    pipe = redis.pipeline()
    pipe.incr(key)
    pipe.expire(key, window_seconds, nx=True)
    count, _ = await pipe.execute()
    return int(count) > limit


class AntiSpam:
    def __init__(self, redis: Redis, *, flood_max: int, flood_window: int) -> None:
        self.redis = redis
        self.flood_max = flood_max
        self.flood_window = flood_window

    async def is_flood(self, chat_id: int, user_id: int) -> bool:
        return await hit_rate_limit(self.redis, f"as:flood:{chat_id}:{user_id}", self.flood_max, self.flood_window)

    async def duplicate_kind(self, chat_id: int, user_id: int, text: str) -> str | None:
        """'self' when the user repeats the same text, 'raid' when many users post it."""
        norm = normalize(text)
        if len(norm) < 15:
            return None
        digest = hashlib.sha1(norm.encode()).hexdigest()[:16]
        own = await hit_rate_limit(self.redis, f"as:dup:{chat_id}:{user_id}:{digest}", 2, 600)
        key = f"as:raid:{chat_id}:{digest}"
        pipe = self.redis.pipeline()
        pipe.sadd(key, user_id)
        pipe.expire(key, 600)
        pipe.scard(key)
        _, _, authors = await pipe.execute()
        if int(authors) >= 3:
            return "raid"
        if own:
            return "self"
        return None
