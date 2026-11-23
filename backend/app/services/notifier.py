"""Outbound Telegram messages shared by the bot and the API (admin log, DMs)."""

from __future__ import annotations

import html
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.config import settings
from app.moderation.entities import CATEGORY_LABELS_RU

log = logging.getLogger(__name__)

_bot: Bot | None = None


def get_bot() -> Bot:
    global _bot
    if _bot is None:
        _bot = Bot(
            settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True)
        )
    return _bot


def user_link(user_id: int, name: str) -> str:
    return f'<a href="tg://user?id={user_id}">{html.escape(name)}</a>'


def categories_ru(categories: list[str]) -> str:
    return ", ".join(CATEGORY_LABELS_RU.get(c, c) for c in categories) or "—"


def excerpt(text: str | None, limit: int = 600) -> str:
    text = (text or "").strip()
    return html.escape(text if len(text) <= limit else text[:limit] + "…")


async def send_admin_log(text: str, keyboard: InlineKeyboardMarkup | None = None, bot: Bot | None = None) -> None:
    if not settings.admin_log_chat_id:
        log.info("ADMIN LOG: %s", text)
        return
    try:
        await (bot or get_bot()).send_message(settings.admin_log_chat_id, text, reply_markup=keyboard)
    except TelegramAPIError as exc:
        log.warning("cannot write to admin log chat: %s", exc)


async def send_dm(
    user_id: int, text: str, keyboard: InlineKeyboardMarkup | None = None, bot: Bot | None = None
) -> bool:
    try:
        await (bot or get_bot()).send_message(user_id, text, reply_markup=keyboard)
        return True
    except TelegramAPIError as exc:
        log.debug("cannot DM %s: %s", user_id, exc)
        return False


def kb(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    """Build an inline keyboard from (text, callback_data|url) tuples."""
    keyboard: list[list[InlineKeyboardButton]] = []
    for row in rows:
        buttons = []
        for text, data in row:
            if data.startswith(("http://", "https://", "tg://")):
                buttons.append(InlineKeyboardButton(text=text, url=data))
            else:
                buttons.append(InlineKeyboardButton(text=text, callback_data=data))
        keyboard.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=keyboard)
