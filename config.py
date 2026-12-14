"""Bot sozlamalari — muhit o'zgaruvchilari (.env) va umumiy konstantalar."""

import os
from dotenv import load_dotenv

load_dotenv()


def _int_list(raw: str, default: list[int]) -> list[int]:
    if not raw:
        return default
    out = []
    for part in raw.split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out or default


BOT_TOKEN = os.getenv("BOT_TOKEN", "")
DB_NAME = os.getenv("DB_PATH", "uzfilm_unified.db")

CHANNEL_1 = os.getenv("CHANNEL_1", "@httpts_uzfilm")
CHANNEL_2 = os.getenv("CHANNEL_2", "@rekuzfilm")
# 3-kanal: tekshirish uchun bot shu kanalda ADMIN bo'lishi shart
CHANNEL_3 = os.getenv("CHANNEL_3", "@Graf_noll")
CHANNEL_3_URL = os.getenv("CHANNEL_3_URL", "https://t.me/Graf_noll")
ANNOUNCE_CHANNEL = os.getenv("ANNOUNCE_CHANNEL", "@httpts_uzfilm")
MOVIE_STORAGE_CHANNEL_ID = int(os.getenv("MOVIE_STORAGE_CHANNEL_ID", "-1004476807027"))
SERIES_STORAGE_CHANNEL_ID = int(os.getenv("SERIES_STORAGE_CHANNEL_ID", "-1004449497780"))
ADMIN_IDS = _int_list(os.getenv("ADMIN_IDS", ""), [8468558516])

# ============ PREMIUM SOZLAMALARI ============
PREMIUM_DAYS = 30
PREMIUM_REMIND_SECONDS = 48 * 3600
PREMIUM_TIERS = {
    1: {"name": "Standart", "emoji": "🥉", "price": 9000, "features": [
        "Standart premium kinolarni ko'rish",
        "Videoni uzata olmaysiz (himoyalangan)",
    ]},
    2: {"name": "VIP", "emoji": "🥈", "price": 15000, "features": [
        "Standart va VIP premium kinolarni ko'rish",
        "Oddiy kinolarni uzata olish",
    ]},
    3: {"name": "Ultra", "emoji": "👑", "price": 29000, "features": [
        "Standart va VIP premium kinolarni ko'rish",
        "Barcha kinolarni uzata olish",
    ]},
}
CONTENT_LEVEL_NAMES = {0: "🆓 Oddiy", 1: "🥉 Standart premium", 2: "🥈 VIP premium"}
CARD_NUMBER = os.getenv("CARD_NUMBER", "5614 6818 5824 2039")
CARD_OWNER = os.getenv("CARD_OWNER", "")
PAYSUPPORT_MARKER = "🆘 To'lov bo'yicha murojaat"

# ============ KIRISH REKLAMASI VA TOKENLAR ============
AD_MIN_SECONDS = 15
AD_REFRESH_SECONDS = 24 * 3600

TOKEN_NAME = "uzfilmtoken"
TOKEN_EMOJI = "🪙"
TOKEN_VALUE_UZS = 1000
TASK_MIN_SECONDS = 15
TASK_REWARD_TOKENS = 1
REF_REWARD_TOKENS = 1

LIST_PAGE_SIZE = 8
EP_PAGE_SIZE = 15
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")
