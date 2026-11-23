import asyncio
import contextlib
import html
from collections.abc import Coroutine
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from aiogram.types import User as TgUser

_background: set[asyncio.Task] = set()


def spawn(coro: Coroutine[Any, Any, Any]) -> asyncio.Task:
    """Run a coroutine in background, keeping a strong reference until it finishes."""
    task = asyncio.create_task(coro)
    _background.add(task)
    task.add_done_callback(_background.discard)
    return task


async def _delete_later(bot: Bot, chat_id: int, message_id: int, delay: float) -> None:
    await asyncio.sleep(delay)
    with contextlib.suppress(TelegramAPIError):
        await bot.delete_message(chat_id, message_id)


def delete_later(bot: Bot, chat_id: int, message_id: int, delay: float = 60) -> None:
    spawn(_delete_later(bot, chat_id, message_id, delay))


async def safe_delete(message: Message) -> bool:
    try:
        await message.delete()
        return True
    except TelegramAPIError:
        return False


def mention(user: TgUser) -> str:
    return f'<a href="tg://user?id={user.id}">{html.escape(user.full_name)}</a>'


def message_text(message: Message) -> str:
    return message.text or message.caption or ""


def hidden_links(message: Message) -> list[str]:
    """URLs hidden behind text_link entities (not visible in the text itself)."""
    entities = (message.entities or []) + (message.caption_entities or [])
    return [e.url for e in entities if e.type == "text_link" and e.url]


def has_link_entities(message: Message) -> bool:
    entities = (message.entities or []) + (message.caption_entities or [])
    return any(e.type in ("url", "text_link") for e in entities)


MEDIA_ATTRS = (
    "photo",
    "video",
    "document",
    "sticker",
    "animation",
    "voice",
    "video_note",
    "audio",
    "contact",
    "location",
    "venue",
    "poll",
    "dice",
    "story",
    "paid_media",
)


def has_media(message: Message) -> bool:
    return any(getattr(message, attr, None) for attr in MEDIA_ATTRS)
