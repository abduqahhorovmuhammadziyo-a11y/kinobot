"""Telegram Mini App initData HMAC-SHA256 tekshiruvi."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def verify_telegram_init_data(init_data: str, bot_token: str, max_age_seconds: int = 86400) -> dict | None:
    """Telegram WebApp `initData` satrini kriptografik tekshiradi.
    Haqiqiy bo'lsa {'user_id': int, 'user': dict, 'auth_date': int} qaytaradi, aks holda None."""
    if not init_data or not bot_token:
        return None
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None

    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError:
        return None
    if max_age_seconds > 0 and time.time() - auth_date > max_age_seconds:
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, received_hash):
        return None

    user_raw = pairs.get("user")
    if not user_raw:
        return None
    try:
        user_obj = json.loads(user_raw)
        user_id = int(user_obj["id"])
    except (ValueError, KeyError, TypeError):
        return None

    return {"user_id": user_id, "user": user_obj, "auth_date": auth_date}
