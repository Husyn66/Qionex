"""Image uploads for listings/services: validation, re-encoding (strips EXIF), storage."""

from __future__ import annotations

import io
import secrets
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings

MAX_SIDE = 1600
MEDIA_PREFIX = "/media/"


class MediaError(ValueError):
    pass


def process_image(raw: bytes) -> bytes:
    """Validate and re-encode an image as JPEG (removes metadata and polyglot payloads)."""
    if len(raw) > settings.media_max_bytes:
        raise MediaError("Файл слишком большой")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=85, optimize=True)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise MediaError("Неподдерживаемый формат изображения") from exc


def save_image(data: bytes) -> str:
    directory = Path(settings.media_dir)
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(16)}.jpg"
    (directory / name).write_bytes(data)
    return f"{MEDIA_PREFIX}{name}"


def load_local_image(url: str | None) -> bytes | None:
    if not url or not url.startswith(MEDIA_PREFIX):
        return None
    name = Path(url[len(MEDIA_PREFIX) :]).name  # no path traversal
    path = Path(settings.media_dir) / name
    return path.read_bytes() if path.is_file() else None
