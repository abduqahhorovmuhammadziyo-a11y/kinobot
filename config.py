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
ANNOUNCE_CHANNEL = os.getenv("ANNOUNCE_CHANNEL", "").strip()
MOVIE_STORAGE_CHANNEL_ID = int(os.getenv("MOVIE_STORAGE_CHANNEL_ID", "-1004476807027"))
SERIES_STORAGE_CHANNEL_ID = int(os.getenv("SERIES_STORAGE_CHANNEL_ID", "-1004449497780"))
ADMIN_IDS = _int_list(os.getenv("ADMIN_IDS", ""), [8468558516])

# ============ PREMIUM SOZLAMALARI ============
PREMIUM_DAYS = 30
PREMIUM_REMIND_SECONDS = 48 * 3600
PREMIUM_PLANS = {
    7: {"days": 7, "name": "7 kunlik", "emoji": "⚡", "price": 5000, "stars": 35, "tokens": 25},
    15: {"days": 15, "name": "15 kunlik", "emoji": "🔥", "price": 9000, "stars": 60, "tokens": 45},
    30: {"days": 30, "name": "30 kunlik", "emoji": "💎", "price": 15000, "stars": 100, "tokens": 75},
}
PREMIUM_TIERS = {
    1: {"name": "Premium", "emoji": "💎", "price": 15000, "features": [
        "Barcha oddiy va premium kinolarni ko'rish",
        "1080p (Full HD) sifatda ko'rish",
        "Barcha kinolarni uzatish (forward) va saqlash",
        "Majburiy obuna va reklamasiz foydalanish",
        "Cheksiz Kino-O'yinlar (XP uchun), kunlik token limiti va kuniga 2 ta Sirli Quti",
        "Ustuvor VIP kino buyurtma",
    ]},
}
CONTENT_LEVEL_NAMES = {0: "🆓 Oddiy", 1: "💎 Premium"}
CARD_NUMBER = os.getenv("CARD_NUMBER", "5614 6818 5824 2039")
CARD_OWNER = os.getenv("CARD_OWNER", "")
PAYSUPPORT_MARKER = "🆘 To'lov bo'yicha murojaat"

# ============ KIRISH REKLAMASI VA TOKENLAR ============
AD_MIN_SECONDS = 15
AD_REFRESH_SECONDS = 24 * 3600

TOKEN_NAME = "uzfilmtoken"
TOKEN_EMOJI = "🪙"
TOKEN_VALUE_UZS = 200
TASK_MIN_SECONDS = 15
TASK_REWARD_TOKENS = 1
REF_REWARD_TOKENS = 1

LIST_PAGE_SIZE = 8
EP_PAGE_SIZE = 15
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")
TMDB_AUTO_TRANSLATE = os.getenv("TMDB_AUTO_TRANSLATE", "1").strip().lower() not in ("0", "false", "no", "off")
TMDB_DEFAULT_CONTENT_LANGUAGE = os.getenv("TMDB_DEFAULT_CONTENT_LANGUAGE", "O'zbekcha").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
FREE_DAILY_AI_LIMIT = int(os.getenv("FREE_DAILY_AI_LIMIT", "5") or 5)
PREMIUM_DAILY_AI_LIMIT = int(os.getenv("PREMIUM_DAILY_AI_LIMIT", "30") or 30)
DAILY_DIGEST_ENABLED = os.getenv("DAILY_DIGEST_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")
DAILY_DIGEST_HOUR = max(0, min(23, int(os.getenv("DAILY_DIGEST_HOUR", "8") or 8)))
DAILY_DIGEST_MINUTE = max(0, min(59, int(os.getenv("DAILY_DIGEST_MINUTE", "0") or 0)))
DAILY_DIGEST_USE_SEARCH = os.getenv("DAILY_DIGEST_USE_SEARCH", "1").strip().lower() not in ("0", "false", "no", "off")

# ============ O'YINLAR MARKAZI VA GAMIFIKATSIYA ============
FREE_DAILY_QUIZ_LIMIT = 5
QUIZ_DAILY_TOKEN_LIMIT = 1
FREE_DAILY_BOX_LIMIT = 1
PREMIUM_BOX_LIMITS = {1: 2, 2: 2, 3: 2}
PREMIUM_TOKEN_MULTIPLIER = 1
DAILY_GAME_TOKEN_CAP = 5
PROMO_DISCOUNT_CHOICES = (30, 50, 70)
GROUP_DAILY_TOKEN_LIMIT = 2
GROUP_GAME_COOLDOWN_SECONDS = 20
DUEL_DAILY_TOKEN_LIMIT = 2
DUEL_QUESTIONS_COUNT = 5
DUEL_WIN_TOKENS = 2
DUEL_DRAW_TOKENS = 0
XP_PER_CORRECT = 15
XP_PER_DUEL_WIN = 40
XP_PER_BOX = 10
XP_PER_WATCH = 5
TRIAL_DAY_TOKEN_COST = 10

# ============ TELEGRAM MINI APP (WEBAPP) ============
def _resolve_webapp_url() -> str:
    explicit = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
    if explicit:
        return explicit
    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if render_url:
        return render_url
    for env_key in ("RAILWAY_PUBLIC_DOMAIN", "KOYEB_PUBLIC_DOMAIN"):
        domain = os.getenv(env_key, "").strip().strip("/")
        if domain:
            return domain if domain.startswith("https://") else f"https://{domain}"
    return ""


WEBAPP_URL = _resolve_webapp_url()
WEBAPP_HOST = os.getenv("WEBAPP_HOST", "0.0.0.0")
WEBAPP_PORT = int(os.getenv("WEBAPP_PORT") or os.getenv("PORT") or "8080")
WEBAPP_DEMO_USER_ID = int(os.getenv("WEBAPP_DEMO_USER_ID", "0") or 0)

# ============ OMMAVIY SEO SAYT (UZFILM 52) ============
SITE_NAME = os.getenv("SITE_NAME", "UZFILM 52").strip() or "UZFILM 52"
SITE_URL = os.getenv("SITE_URL", "").strip().rstrip("/") or WEBAPP_URL
SITE_DESCRIPTION = os.getenv(
    "SITE_DESCRIPTION",
    "UZFILM 52 — O'zbek tilidagi eng yangi kinolar, seriallar, multfilmlar va premyeralar katalogi. "
    "Treyler, reyting, tavsif va Telegram botda 720p/1080p HD ko'rish.",
).strip()
GOOGLE_SITE_VERIFICATION = os.getenv(
    "GOOGLE_SITE_VERIFICATION",
    "LtDClK44W2XF5ERwtG9gXAtyoRONsnuc0sfkSyP0GtM",
).strip()
