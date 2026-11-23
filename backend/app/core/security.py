"""Telegram Mini App `initData` validation (HMAC-SHA256), per
https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl


class InitDataError(ValueError):
    pass


@dataclass(slots=True)
class WebAppUser:
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None
    is_premium: bool = False
    photo_url: str | None = None


@dataclass(slots=True)
class InitData:
    user: WebAppUser
    auth_date: int
    query_id: str | None
    start_param: str | None
    raw: dict[str, str]


def _secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    """Build a correctly signed initData query string (used by tests and the dev tools)."""
    from urllib.parse import urlencode

    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    digest = hmac.new(_secret_key(bot_token), check.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


def validate_init_data(init_data: str, bot_token: str, *, max_age_seconds: int = 86400) -> InitData:
    if not init_data:
        raise InitDataError("empty init data")
    if not bot_token:
        raise InitDataError("bot token is not configured")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise InitDataError("malformed init data") from exc
    data = dict(pairs)
    if len(data) != len(pairs):
        raise InitDataError("duplicate keys")
    received_hash = data.pop("hash", None)
    if not received_hash:
        raise InitDataError("hash is missing")

    check_string = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    expected = hmac.new(_secret_key(bot_token), check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        raise InitDataError("signature mismatch")

    try:
        auth_date = int(data.get("auth_date", "0"))
    except ValueError as exc:
        raise InitDataError("bad auth_date") from exc
    now = int(time.time())
    if auth_date <= 0 or (max_age_seconds and now - auth_date > max_age_seconds):
        raise InitDataError("init data expired")
    if auth_date - now > 300:
        raise InitDataError("auth_date in the future")

    try:
        user_raw = json.loads(data["user"])
        user = WebAppUser(
            id=int(user_raw["id"]),
            first_name=str(user_raw.get("first_name", "")),
            last_name=user_raw.get("last_name"),
            username=user_raw.get("username"),
            language_code=user_raw.get("language_code"),
            is_premium=bool(user_raw.get("is_premium", False)),
            photo_url=user_raw.get("photo_url"),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise InitDataError("user payload is missing or invalid") from exc

    return InitData(
        user=user,
        auth_date=auth_date,
        query_id=data.get("query_id"),
        start_param=data.get("start_param"),
        raw=data,
    )
