from aiogram import Bot
from aiogram.filters import BaseFilter
from aiogram.types import (
    CallbackQuery,
    ChatJoinRequest,
    ChatMemberUpdated,
    Message,
    MessageReactionUpdated,
)
from redis.asyncio import Redis

from app.config import settings

ChatEvent = Message | ChatJoinRequest | ChatMemberUpdated | MessageReactionUpdated


class IsCommunity(BaseFilter):
    """Matches events from the community supergroup (any supergroup if COMMUNITY_CHAT_ID is not set)."""

    async def __call__(self, event: ChatEvent) -> bool:
        chat = event.chat
        if settings.community_chat_id:
            return chat.id == settings.community_chat_id
        return chat.type == "supergroup"


class IsBotAdmin(BaseFilter):
    """Community admins configured in ADMIN_IDS or flagged in DB (checked by handlers)."""

    async def __call__(self, event: Message | CallbackQuery) -> bool:
        user = event.from_user
        return bool(user and user.id in settings.admin_ids)


async def is_chat_admin(bot: Bot, redis: Redis, chat_id: int, user_id: int) -> bool:
    if user_id in settings.admin_ids:
        return True
    key = f"chat:admins:{chat_id}"
    cached = await redis.smembers(key)
    if not cached:
        admins = await bot.get_chat_administrators(chat_id)
        ids = [str(a.user.id) for a in admins] or ["0"]
        await redis.sadd(key, *ids)
        await redis.expire(key, 600)
        cached = set(ids)
    return str(user_id) in cached
