from app.config import settings


def miniapp_link(start_param: str | None = None) -> str:
    """t.me deep link that opens the Mini App (works in groups, unlike web_app buttons)."""
    base = f"https://t.me/{settings.bot_username}/{settings.miniapp_short_name}"
    return f"{base}?startapp={start_param}" if start_param else base


def bot_link(start: str | None = None) -> str:
    base = f"https://t.me/{settings.bot_username}"
    return f"{base}?start={start}" if start else base
