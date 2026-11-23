"""Download images (photos, stickers, thumbnails) from Telegram for AI moderation."""

from __future__ import annotations

import io
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

log = logging.getLogger(__name__)
MAX_FILE = 5 * 1024 * 1024


async def _download(bot: Bot, file_id: str, size: int | None) -> bytes | None:
    if size and size > MAX_FILE:
        return None
    try:
        buffer = io.BytesIO()
        await bot.download(file_id, destination=buffer)
        return buffer.getvalue()
    except (TelegramAPIError, OSError) as exc:
        log.warning("cannot download %s: %s", file_id, exc)
        return None


async def collect_images(bot: Bot, message: Message) -> list[bytes]:
    """Return image bytes suitable for the vision models (JPEG/PNG/WEBP)."""
    candidates: list[tuple[str, int | None]] = []
    if message.photo:
        # Pick the biggest size that is <= ~1280px to save bandwidth.
        sizes = sorted(message.photo, key=lambda p: p.width)
        best = next((p for p in reversed(sizes) if p.width <= 1280), sizes[0])
        candidates.append((best.file_id, best.file_size))
    if message.sticker:
        st = message.sticker
        if not st.is_animated and not st.is_video:
            candidates.append((st.file_id, st.file_size))
        elif st.thumbnail:
            candidates.append((st.thumbnail.file_id, st.thumbnail.file_size))
    for attr in ("animation", "video", "video_note", "document"):
        media = getattr(message, attr, None)
        if not media:
            continue
        mime = getattr(media, "mime_type", None) or ""
        if attr == "document" and mime in ("image/jpeg", "image/png", "image/webp"):
            candidates.append((media.file_id, media.file_size))
        elif getattr(media, "thumbnail", None):
            candidates.append((media.thumbnail.file_id, media.thumbnail.file_size))
    images: list[bytes] = []
    for file_id, size in candidates[:3]:
        data = await _download(bot, file_id, size)
        if data:
            images.append(data)
    return images
