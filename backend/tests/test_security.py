import json
import time

import pytest

from app.core.security import InitDataError, sign_init_data, validate_init_data

TOKEN = "123456:TEST-TOKEN"


def _init(**overrides):
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps({"id": 42, "first_name": "Merdan", "username": "merdan", "language_code": "tk"}),
    }
    fields.update(overrides)
    return sign_init_data(fields, TOKEN)


def test_valid_init_data():
    data = validate_init_data(_init(), TOKEN)
    assert data.user.id == 42
    assert data.user.username == "merdan"


def test_tampered_payload_is_rejected():
    raw = _init().replace("Merdan", "Hacker")
    with pytest.raises(InitDataError, match="signature"):
        validate_init_data(raw, TOKEN)


def test_wrong_bot_token_is_rejected():
    with pytest.raises(InitDataError):
        validate_init_data(_init(), "999:OTHER")


def test_expired_init_data():
    raw = _init(auth_date=str(int(time.time()) - 100_000))
    with pytest.raises(InitDataError, match="expired"):
        validate_init_data(raw, TOKEN, max_age_seconds=86400)


def test_missing_hash():
    with pytest.raises(InitDataError):
        validate_init_data("auth_date=1&user=%7B%7D", TOKEN)


def test_signature_field_is_part_of_check_string():
    raw = _init(signature="abc")
    assert validate_init_data(raw, TOKEN).raw["signature"] == "abc"
