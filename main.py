import asyncio
import io
import re
import time
from html import escape
from urllib.parse import quote
from datetime import datetime, timezone, timedelta
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command, CommandObject, StateFilter
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove, ChatMemberUpdated, ChatJoinRequest,
    LabeledPrice, PreCheckoutQuery, ForceReply, BufferedInputFile,
    InlineQuery, InlineQueryResultArticle, InlineQueryResultCachedPhoto, InputTextMessageContent,
    MenuButtonWebApp, WebAppInfo,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.fsm.storage.memory import MemoryStorage
from config import (
    BOT_TOKEN,
    CHANNEL_1, CHANNEL_2, CHANNEL_3, CHANNEL_3_URL,
    MOVIE_STORAGE_CHANNEL_ID, SERIES_STORAGE_CHANNEL_ID, ADMIN_IDS,
    PREMIUM_DAYS, PREMIUM_REMIND_SECONDS, PREMIUM_PLANS, PREMIUM_TIERS, CONTENT_LEVEL_NAMES,
    CARD_NUMBER, CARD_OWNER, PAYSUPPORT_MARKER,
    AD_MIN_SECONDS, AD_REFRESH_SECONDS,
    TOKEN_NAME, TOKEN_EMOJI, TOKEN_VALUE_UZS,
    TASK_MIN_SECONDS, TASK_REWARD_TOKENS, REF_REWARD_TOKENS,
    LIST_PAGE_SIZE, EP_PAGE_SIZE, TMDB_API_KEY,
    TRIAL_DAY_TOKEN_COST, PREMIUM_TOKEN_MULTIPLIER,
    WEBAPP_URL, WEBAPP_HOST, WEBAPP_PORT, WEBAPP_DEMO_USER_ID,
    DAILY_DIGEST_ENABLED, DAILY_DIGEST_HOUR, DAILY_DIGEST_MINUTE, DAILY_DIGEST_USE_SEARCH,
)
from db import (
    init_db,
    add_movie, get_movie, delete_movie, count_movies,
    add_series, get_series, delete_series, count_series,
    add_episode, get_episodes, get_episodes_count, get_next_episode_number, delete_episode,
    set_seasons_count, delete_season, clear_season_episodes,
    add_user, get_all_users, count_users, remove_user,
    get_premium_expiry, is_premium_active, grant_premium, revoke_premium,
    count_active_premium, get_active_premium_ids,
    get_payments_summary, set_content_level, get_premium_tier, get_premium_info, count_active_by_tier,
    create_payment_request, count_pending_requests, count_approved_requests,
    approve_payment_request, reject_payment_request,
    get_ad, set_ad, has_passed_ad, mark_ad_passed, count_ad_passed,
    get_ad_settings, set_ad_enabled, set_movie_hd,
    get_movies_without_hd, count_movies_without_hd,
    record_referral, get_pending_referrer, confirm_referral, get_referral_stats,
    get_ad_task_settings, get_ad_task, set_ad_task, deactivate_ad_task,
    has_done_task, count_task_done, complete_ad_task,
    get_tokens, get_total_tokens, spend_tokens_for_premium,
    create_request, finish_request, count_pending_orders,
    record_source, has_unpassed_source, mark_source_passed, get_source_stats, count_users_without_source,
    add_sponsor, get_active_sponsors, get_recent_finished_sponsors, get_sponsor, find_active_sponsor_by_chat,
    deactivate_sponsor, record_sponsor_seen, get_sponsor_stats,
    record_sponsor_join_request, has_sponsor_join_request,
    add_announce_channel, list_announce_channels, get_announce_channel, delete_announce_channel,
    get_active_discount, consume_active_discount, calc_discounted_price,
    get_episode, search_content, get_latest_content, get_random_content,
    is_favorite, toggle_favorite, get_favorites, strip_html,
    increment_views, get_top_content, update_content_field, apply_tmdb_to_content,
    get_expiring_premium_users, mark_premium_reminded, extract_title,
    record_watch, get_rating_stats, get_content_subscribers,
    record_stars_payment,
    get_catalog_snapshot,
    is_daily_digest_enabled, has_daily_digest_sent, record_daily_digest, get_recent_digest_codes,
)
from keyboards.modern import (
    BTN_MENU_HOME, BTN_MENU_CATALOG, BTN_MENU_SEARCH, BTN_MENU_PROFILE, BTN_MENU_PREMIUM,
    compact_user_reply_panel, dashboard_keyboard, movie_keyboard,
    seasons_keyboard, episodes_keyboard, episode_player_keyboard, trailer_buttons,
)
from services.metadata import format_card_badges, append_movie_footer, format_storage_caption
from services.hooks import hooks
from services.tmdb import (
    search_tmdb,
    search_tmdb_candidates,
    fetch_tmdb_details,
    download_poster,
    extract_meta_dict,
    build_tmdb_caption,
    validate_trailer_url,
)
from services.ui import dashboard_text
from handlers.modern import router as modern_router
from handlers.quiz import router as quiz_router, BTN_QUIZ_ADMIN
from handlers.games import router as games_router, open_duel_for_user, group_kinogame_command
from handlers.premium import router as premium_router, BTN_PROMO_ADMIN, BTN_PROMO_ADD_ADMIN
from services.daily_digest import (
    build_daily_digest_html,
    generate_daily_recommendation,
    is_in_digest_window,
    uz_now,
)
from handlers.quick_import import router as quick_import_router, BTN_QUICK_IMPORT
from handlers.ai_mode import router as ai_mode_router
from handlers.daily_digest import router as daily_digest_router, BTN_DAILY_DIGEST
from webapp.server import start_webapp_runner

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
dp.include_router(modern_router)
dp.include_router(quiz_router)
dp.include_router(games_router)
dp.include_router(premium_router)
dp.include_router(quick_import_router)
dp.include_router(ai_mode_router)
dp.include_router(daily_digest_router)

# ============ KIRISH REKLAMASI VA TOKEN HOLATI ============
AD_OPENED = {}        # {user_id: vaqt}
AD_REMINDED = set()   # eslatma yuborilgan reklama versiyalari
TASK_OPENED = {}      # {user_id: vaqt}

BOT_USERNAME = None

# Admin yuborgan qismlar vaqtincha shu yerda yig'iladi: {user_id: [(message_id, file_id), ...]}
PENDING_EPISODES = {}
# Hozir saqlanayotgan adminlar (tugma ikki marta bosilmasligi uchun)
SAVING_USERS = set()

# Tugma matnlari - bitta manbadan, klaviatura va filtr bir xil bo'lishi uchun
BTN_ADD_MOVIE = "➕ Kino qo'shish"
BTN_DEL_MOVIE = "🗑 Kino o'chirish"
BTN_ADD_SERIES = "📺 Serial qo'shish"
BTN_DEL_SERIES = "🗑 Serial o'chirish"
BTN_ADD_EPISODE = "🎬 Qism qo'shish"
BTN_DEL_EPISODE = "✂️ Qism o'chirish"
BTN_ADD_SEASON = "➕ Mavsum qo'shish"
BTN_DEL_SEASON = "➖ Mavsum o'chirish"
BTN_SERIES_MENU = "📺 Serial"
BTN_BACK = "⬅️ Orqaga"
BTN_PREMIUM_MENU = "💎 Premium boshqaruvi"
BTN_GRANT_PREMIUM = "➕ Premium berish"
BTN_REVOKE_PREMIUM = "➖ Premium olib tashlash"
BTN_CHECK_PREMIUM = "🔍 Premium holati"
BTN_TOGGLE_CONTENT = "🔁 Kontent turini o'zgartirish"
BTN_PREMIUM_USER = "💎 Premium"
BTN_STATS = "📊 Statistika"
BTN_BROADCAST = "📢 Reklama yuborish"
BTN_AD = "📣 Kirish reklamasi"
BTN_ADD_HD = "🎞 1080p qo'shish"
BTN_FREE = "🎁 Tekin premium"
BTN_WALLET = "🪙 Hamyonim"
BTN_FEEDBACK = "📨 Taklif / shikoyat"
BTN_PREMIUM_ORDER = "⭐ Premium buyurtma"
BTN_SOURCES = "🔗 Manbalar (Instagram)"
BTN_SPONSORS = "📢 Homiy kanallar"
BTN_ANNOUNCE_CHANNELS = "📡 E'lon kanallari"
BTN_TASK = "🎯 Reklama topshirig'i"
BTN_ORDER = "🎬 Kino buyurtma berish"
BTN_ALL_MOVIES = "📂 Barcha kinolar"
BTN_SEARCH = "🔍 Qidirish"
BTN_CATALOG = "🆕 Yangi kinolar"
BTN_TOP = "🔥 Top kinolar"
BTN_RANDOM = "🎲 Tasodifiy kino"
BTN_FAVORITES = "❤️ Sevimlilar"
BTN_EDIT_CONTENT = "✏️ Kontent tahrirlash"

ALL_PANEL_BUTTONS = {
    BTN_ADD_MOVIE, BTN_DEL_MOVIE, BTN_ADD_SERIES, BTN_DEL_SERIES,
    BTN_ADD_EPISODE, BTN_DEL_EPISODE, BTN_ADD_SEASON, BTN_DEL_SEASON,
    BTN_SERIES_MENU, BTN_BACK, BTN_PREMIUM_MENU, BTN_GRANT_PREMIUM,
    BTN_REVOKE_PREMIUM, BTN_CHECK_PREMIUM, BTN_TOGGLE_CONTENT,
    BTN_PREMIUM_USER, BTN_STATS, BTN_BROADCAST, BTN_AD, BTN_ADD_HD,
    BTN_FREE, BTN_WALLET, BTN_FEEDBACK, BTN_PREMIUM_ORDER,
    BTN_SOURCES, BTN_SPONSORS, BTN_ANNOUNCE_CHANNELS, BTN_TASK, BTN_ORDER, BTN_ALL_MOVIES,
    BTN_SEARCH, BTN_CATALOG, BTN_TOP, BTN_RANDOM, BTN_FAVORITES, BTN_EDIT_CONTENT,
    BTN_MENU_HOME, BTN_MENU_CATALOG, BTN_MENU_SEARCH, BTN_MENU_PROFILE, BTN_MENU_PREMIUM,
    BTN_QUIZ_ADMIN, BTN_PROMO_ADMIN, BTN_PROMO_ADD_ADMIN, BTN_QUICK_IMPORT, BTN_DAILY_DIGEST,
}
SEARCH_CACHE = {}  # {user_id: (query, results)}
# =====================================


class AddMovie(StatesGroup):
    waiting_code = State()
    waiting_video = State()
    waiting_hd_choice = State()
    waiting_hd = State()
    waiting_poster = State()
    waiting_info = State()
    waiting_trailer = State()
    waiting_premium = State()


class DeleteMovie(StatesGroup):
    waiting_code = State()


class AddSeries(StatesGroup):
    waiting_code = State()
    waiting_seasons_count = State()
    waiting_episode_video = State()
    waiting_poster = State()
    waiting_info = State()
    waiting_trailer = State()
    waiting_premium = State()


class DeleteSeries(StatesGroup):
    waiting_code = State()


class AddEpisode(StatesGroup):
    waiting_code = State()
    waiting_season = State()
    waiting_video = State()


class DeleteEpisode(StatesGroup):
    waiting_code = State()
    waiting_season = State()
    waiting_episode = State()


class AddSeason(StatesGroup):
    waiting_code = State()
    waiting_video = State()


class DeleteSeason(StatesGroup):
    waiting_code = State()
    waiting_season = State()
    waiting_confirm = State()


class GrantPremium(StatesGroup):
    waiting_user_id = State()
    waiting_tier = State()
    waiting_days = State()


class RevokePremium(StatesGroup):
    waiting_user_id = State()


class CheckPremium(StatesGroup):
    waiting_user_id = State()


class ToggleContent(StatesGroup):
    waiting_code = State()
    waiting_level = State()


class AnnouncePromo(StatesGroup):
    waiting_video = State()


class Broadcast(StatesGroup):
    waiting_content = State()


class SetAd(StatesGroup):
    waiting_url = State()


class PayReceipt(StatesGroup):
    waiting_photo = State()


class SetTask(StatesGroup):
    waiting_url = State()


class SponsorAdd(StatesGroup):
    waiting_chat = State()
    waiting_url = State()
    waiting_target = State()


class AnnounceChannelAdd(StatesGroup):
    waiting_chat = State()
    waiting_url = State()


class SourceName(StatesGroup):
    waiting_name = State()


class Feedback(StatesGroup):
    waiting_message = State()


class PremiumOrder(StatesGroup):
    waiting_message = State()


class AdminReply(StatesGroup):
    waiting_text = State()


class AddHD(StatesGroup):
    waiting_code = State()
    waiting_video = State()


class EditContent(StatesGroup):
    waiting_code = State()
    waiting_field = State()
    waiting_value = State()


class TmdbLookup(StatesGroup):
    waiting_query = State()
    waiting_pick = State()
    waiting_confirm = State()
    waiting_edit_title = State()
    waiting_edit_overview = State()


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def code_exists(code: str) -> bool:
    return get_movie(code) is not None or get_series(code) is not None


UZ_TZ = timezone(timedelta(hours=5))  # O'zbekiston vaqti


def fmt_time(ts: int) -> str:
    return datetime.fromtimestamp(ts, UZ_TZ).strftime("%d.%m.%Y %H:%M")


def fmt_price(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " so'm"


def tier_label(tier: int) -> str:
    return "💎 Premium" if int(tier or 0) >= 1 else "🆓 Oddiy"


def can_access(user_id: int, level: int) -> bool:
    """Oddiy (0) hamma uchun; Premium (1) faol Premium obunachilar va adminlar uchun."""
    if level <= 0 or is_admin(user_id):
        return True
    return get_premium_tier(user_id) >= 1


def can_forward(user_id: int, level: int) -> bool:
    """Videoni uzatish (forward) va saqlash huquqi: admin va faol Premium obunachilar uchun ochiq."""
    if is_admin(user_id):
        return True
    return get_premium_tier(user_id) >= 1


def premium_label(item: dict) -> str:
    if item.get("premium_level", 0) <= 0:
        return ""
    return "💎 <b>PREMIUM</b>\n\n"


def days_from_payload(payload: str) -> int:
    try:
        days = int(payload.split("_")[1])
        return days if 1 <= days <= 366 else PREMIUM_DAYS
    except (IndexError, ValueError):
        return PREMIUM_DAYS


PREMIUM_BENEFITS = (
    "• 🎬 Barcha oddiy va eksklyuziv Premium kinolar\n"
    "• 🎞 1080p (Full HD) sifatda tomosha qilish\n"
    "• 📤 Barcha kinolarni uzatish (forward) va saqlash\n"
    "• 🎮 Cheksiz Kino-O'yinlar (XP uchun), kunlik token limiti va kuniga 2 ta Sirli Quti\n"
    "• ⭐ Ustuvor VIP kino buyurtma\n"
    "• 🚫 Majburiy obuna va reklamasiz foydalanish"
)


def token_cost(tier: int) -> int:
    """30 kunlik tarifning token narxi"""
    return PREMIUM_PLANS[30]["tokens"]


def _effective_plan_prices(user_id: int | None, days: int) -> dict | None:
    plan = PREMIUM_PLANS.get(days)
    if not plan:
        return None
    discount = get_active_discount(user_id) if user_id else None
    pct = discount["percent"] if discount else 0
    return {
        "days": days,
        "emoji": plan["emoji"],
        "name": plan["name"],
        "orig_price": plan["price"],
        "price": calc_discounted_price(plan["price"], pct, minimum=100) if pct else plan["price"],
        "orig_stars": plan["stars"],
        "stars": calc_discounted_price(plan["stars"], pct, minimum=1) if pct else plan["stars"],
        "orig_tokens": plan["tokens"],
        "tokens": calc_discounted_price(plan["tokens"], pct, minimum=1) if pct else plan["tokens"],
        "discount": discount,
        "discount_percent": pct,
    }


def tiers_text(user_id: int | None = None) -> str:
    parts = []
    discount = get_active_discount(user_id) if user_id else None
    for days in PREMIUM_PLANS:
        ep = _effective_plan_prices(user_id, days)
        if ep["discount_percent"]:
            parts.append(
                f"{ep['emoji']} <b>{days} kun</b> — "
                f"<s>{fmt_price(ep['orig_price'])}</s> <b>{fmt_price(ep['price'])}</b> "
                f"(<b>{ep['stars']} ⭐</b> / <b>{ep['tokens']} {TOKEN_EMOJI}</b>)"
            )
        else:
            parts.append(
                f"{ep['emoji']} <b>{days} kun</b> — <b>{fmt_price(ep['price'])}</b> "
                f"(yoki <b>{ep['stars']} ⭐</b> / <b>{ep['tokens']} {TOKEN_EMOJI}</b>)"
            )
    header = (
        f"🔥 <b>Faol promokod:</b> <code>{escape(discount['code'])}</code> (<b>-{discount['percent']}%</b> chegirma!)\n"
        if discount else ""
    )
    return header + "\n".join(parts)


def terms_text() -> str:
    return (
        "📄 <b>UZFILM Premium shartlari</b>\n\n"
        f"• Yagona <b>💎 UZFILM PREMIUM</b> — barcha imkoniyatlar bitta paketda.\n\n"
        f"• Muddat paketlari:\n{tiers_text()}\n\n"
        f"• Imkoniyatlar:\n{PREMIUM_BENEFITS}\n\n"
        "• To'lov <b>💳 Karta orqali</b> (chek yuborish), <b>⭐ Telegram Stars</b> (avtomatik) "
        f"yoki o'yinlardan yig'ilgan <b>{TOKEN_NAME} ({TOKEN_EMOJI})</b> orqali amalga oshiriladi.\n"
        "• Qayta to'lovda muddat amaldagi obunaga qo'shiladi.\n"
        "• To'lov bilan bog'liq muammo bo'lsa, «🆘 To'lov yordami» tugmasini bosing."
    )


def tiers_keyboard(current_tier: int = 0, min_tier: int = 1, user_id: int | None = None) -> InlineKeyboardMarkup:
    rows = []
    for days, p in PREMIUM_PLANS.items():
        prefix = "🔄 " if current_tier >= 1 else ""
        ep = _effective_plan_prices(user_id, days) if user_id is not None else None
        if ep and ep["discount_percent"]:
            btn_text = (
                f"{prefix}{ep['emoji']} {days} kun — {fmt_price(ep['price'])} "
                f"({ep['stars']} ⭐) -{ep['discount_percent']}%"
            )
        else:
            btn_text = f"{prefix}{p['emoji']} {days} kun — {fmt_price(p['price'])} ({p['stars']} ⭐)"
        rows.append([InlineKeyboardButton(text=btn_text, callback_data=f"buy_plan:{days}")])
    rows.append([
        InlineKeyboardButton(text=f"{TOKEN_EMOJI} Token bilan", callback_data="wallet_open"),
        InlineKeyboardButton(text="🎁 Do'stga sovg'a", callback_data="gift_menu"),
    ])
    rows.append([
        InlineKeyboardButton(text="🎟 Promokod", callback_data="promo_enter"),
        InlineKeyboardButton(text="🎁 Tekin token", callback_data="free_menu"),
    ])
    rows.append([
        InlineKeyboardButton(text="📄 Shartlar", callback_data="terms_open"),
        InlineKeyboardButton(text="🆘 To'lov yordami", callback_data="paysupport_open"),
    ])
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def content_level_keyboard(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=name, callback_data=f"{prefix}:{level}")]
        for level, name in CONTENT_LEVEL_NAMES.items()
    ])


async def send_premium_offer(chat_id: int, user_id: int, locked: bool = False, need_level: int = 0,
                             note: str = "", item: dict | None = None, kind: str = ""):
    info = get_premium_info(user_id)
    current = 1 if info and info[0] > int(time.time()) else 0
    head = note
    if locked and item:
        icon = "🎬" if kind == "movie" else "📺"
        title = escape(item.get("title") or f"#{item.get('code', '')}")
        badges = format_card_badges(item, get_rating_stats(kind, item["code"])) if kind else ""
        head = (
            f"🔒 <b>{icon} {title}</b> — Premium kontent!{badges}\n\n"
            "Ko'rish, <b>1080p</b> yuklash va <b>uzatish (forward)</b> uchun "
            "<b>💎 UZFILM PREMIUM</b>ni yoqing:\n\n"
        )
    elif locked and need_level:
        head = "🔒 <b>Bu Premium kontent.</b> Ko'rish va 1080p / uzatish uchun Premium kerak.\n\n"

    if current:
        text = (
            head +
            f"💎 <b>Premium faol</b>\n\nTugash vaqti: <b>{fmt_time(info[0])}</b>\n\n"
            f"Muddatni uzaytirishingiz mumkin:\n{tiers_text(user_id)}"
        )
    else:
        if not head:
            head = "💎 <b>UZFILM PREMIUM</b>\n\n"
        text = (
            head + f"<b>Muddat paketlari:</b>\n{tiers_text(user_id)}\n\n"
            f"<b>Barcha imkoniyatlar:</b>\n{PREMIUM_BENEFITS}"
        )

    kb = tiers_keyboard(current, user_id=user_id)
    if locked and item and kind:
        t_btns = trailer_buttons(item, kind)
        if t_btns:
            kb = InlineKeyboardMarkup(inline_keyboard=[t_btns] + kb.inline_keyboard)
    if locked and item and item.get("poster_file_id"):
        try:
            await bot.send_photo(chat_id, item["poster_file_id"], caption=text[:1024],
                                 parse_mode="HTML", reply_markup=kb)
            return
        except Exception:
            pass
    await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


SPONSOR_OK_CACHE = {}      # {(homiy_id, user_id): vaqt} - a'zo bo'lganlar uchun qisqa kesh
SPONSOR_CACHE_TTL = 60     # soniya
SPONSOR_ERR_NOTIFIED = {}  # {homiy_id: oxirgi_xabar_vaqti}


def _is_transient_network_error(err: Exception) -> bool:
    """Vaqtinchalik tarmoq/ulanish uzilishlarini kanal admin-huquqi xatolaridan ajratadi."""
    if isinstance(err, (TelegramNetworkError, asyncio.TimeoutError, ConnectionError, OSError)):
        return True
    msg = str(err).lower()
    return any(
        tok in msg
        for tok in (
            "clientconnectorerror",
            "connection reset by peer",
            "cannot connect to host",
            "server disconnected",
            "timeout",
            "network is unreachable",
            "bad gateway",
            "service unavailable",
        )
    )


async def _notify_sponsor_error(sp: dict, err: Exception):
    if _is_transient_network_error(err):
        return
    now = time.time()
    if now - SPONSOR_ERR_NOTIFIED.get(sp["id"], 0) < 3600:
        return
    SPONSOR_ERR_NOTIFIED[sp["id"]] = now
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                f"⚠️ <b>Homiy kanalni tekshirib bo'lmadi:</b> {escape(sp['title'])}\n"
                f"Bot kanalda <b>admin</b> ekanini tekshiring.\n"
                f"Xato: <code>{escape(str(err)[:180])}</code>",
                parse_mode="HTML",
            )
        except Exception:
            pass


async def get_missing_sponsors(user_id: int, bypass_cache: bool = False) -> list[dict]:
    """Obuna bo'linmagan faol homiy kanallar ro'yxatini qaytaradi.
    Admin va faol Premium egalari uchun bo'sh ro'yxat qaytaradi."""
    if is_admin(user_id) or is_premium_active(user_id):
        return []
    missing = []
    for sp in get_active_sponsors():
        key = (sp["id"], user_id)
        if not bypass_cache and time.time() - SPONSOR_OK_CACHE.get(key, 0) < SPONSOR_CACHE_TTL:
            continue
        m = None
        last_err = None
        for attempt in range(2):
            try:
                m = await bot.get_chat_member(sp["chat_id"], user_id)
                last_err = None
                break
            except Exception as e:
                last_err = e
                if _is_transient_network_error(e) and attempt == 0:
                    await asyncio.sleep(0.6)
                    continue
                break
        if last_err is not None:
            print(f"Homiy kanalni tekshirib bo'lmadi ({sp['title']}): {last_err}")
            await _notify_sponsor_error(sp, last_err)
            continue
        is_member = m.status in ("creator", "administrator", "member") or (
            m.status == "restricted" and getattr(m, "is_member", True)
        )
        if not is_member and has_sponsor_join_request(sp["id"], user_id):
            is_member = True
        event = record_sponsor_seen(sp["id"], user_id, is_member)
        if is_member:
            SPONSOR_OK_CACHE[key] = time.time()
        else:
            SPONSOR_OK_CACHE.pop(key, None)
            missing.append(sp)
        if event and event["finished"]:
            for admin_id in ADMIN_IDS:
                try:
                    await bot.send_message(
                        admin_id,
                        f"🎯 <b>{escape(sp['title'])}</b> maqsadiga yetdi: <b>{event['joined_total']}</b> ta obuna "
                        f"(maqsad: {event['target']}).\nMajburiy obunadan avtomatik olib tashlandi.",
                        parse_mode="HTML"
                    )
                except Exception:
                    pass
    return missing


async def check_sponsors(user_id: int, bypass_cache: bool = False) -> bool:
    """Admin qo'shgan homiy kanal/guruhlarga a'zolikni tekshiradi."""
    return len(await get_missing_sponsors(user_id, bypass_cache=bypass_cache)) == 0


async def check_channels(user_id: int, bypass_cache: bool = False) -> bool:
    """Majburiy homiy kanallarga a'zolik (admin va premium egalari tekshirilmaydi)."""
    if is_admin(user_id) or is_premium_active(user_id):
        return True
    return await check_sponsors(user_id, bypass_cache=bypass_cache)


def check_ad(user_id: int) -> bool:
    """Majburiy reklamadan o'tganmi (reklama o'chiq bo'lsa, admin va premium egalari uchun doim True)"""
    if is_admin(user_id) or is_premium_active(user_id):
        return True
    ad = get_ad()
    return ad is None or has_passed_ad(user_id, ad["version"])


async def check_subscription(user_id: int) -> bool:
    return await check_channels(user_id) and check_ad(user_id)


def subscription_keyboard(sponsors: list[dict] | None = None) -> InlineKeyboardMarkup:
    rows = []
    target_list = sponsors if sponsors is not None else get_active_sponsors()
    for sp in target_list:
        rows.append([InlineKeyboardButton(text=f"📢 {sp['title']}"[:50], url=sp["url"])])
    rows.append([InlineKeyboardButton(text="✅ Obunani tekshirish", callback_data="check_sub")])
    rows.append([InlineKeyboardButton(text="🎁 Tekin premium olish", callback_data="w_free")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


AD_PROMPT_TEXT = (
    "💙 <b>Botni qo'llab-quvvatlang!</b>\n\n"
    "Reklamaga kirishingiz botimizning kelajagi uchun katta moliyaviy yordam bo'ladi. "
    "Aynan shu orqali yangi kino va seriallarni sizga tekin yetkazib bera olamiz.\n\n"
    "Hamkorligingiz uchun oldindan rahmat! 🙏\n\n"
    "Davom etish uchun pastdagi tugmani bosing 👇"
)


async def send_ad_prompt(chat_id: int):
    await bot.send_message(
        chat_id, AD_PROMPT_TEXT, parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎁 Reklamani ochish", callback_data="ad_open")],
            [InlineKeyboardButton(text="🎁 Tekin premium olish", callback_data="w_free")],
        ])
    )


async def on_gate_passed(user_id: int):
    """Foydalanuvchi kanallar va majburiy reklamadan o'tganda chaqiriladi:
    - manba (Instagram) statistikasida «to'liq o'tgan» deb belgilaydi;
    - taklif qilingan bo'lsa, taklifni tasdiqlab, taklif qiluvchiga token beradi."""
    referrer_id = get_pending_referrer(user_id)
    if not referrer_id and not has_unpassed_source(user_id):
        return
    if not (await check_channels(user_id) and check_ad(user_id)):
        return
    mark_source_passed(user_id)
    if not referrer_id:
        return
    result = confirm_referral(user_id, REF_REWARD_TOKENS)
    if not result:
        return
    try:
        await bot.send_message(
            referrer_id,
            "👥 Do'stingiz qo'shildi va taklif tasdiqlandi!\n\n"
            f"{TOKEN_EMOJI} Sizga <b>+{REF_REWARD_TOKENS} {TOKEN_NAME}</b> berildi.\n"
            f"Balans: <b>{result['balance']} {TOKEN_EMOJI}</b> "
            f"(≈ {fmt_price(result['balance'] * TOKEN_VALUE_UZS)})\n"
            f"Tasdiqlangan takliflar: <b>{result['confirmed']}</b>",
            parse_mode="HTML"
        )
    except Exception:
        pass


async def pass_gate(chat_id: int, user_id: int, bypass_cache: bool = False) -> bool:
    """1-bosqich: kanallar. 2-bosqich: majburiy reklama (alohida xabar bilan).
    O'tmagan bo'lsa, tegishli xabarni yuboradi va False qaytaradi."""
    missing = await get_missing_sponsors(user_id, bypass_cache=bypass_cache)
    if missing:
        await bot.send_message(chat_id, SUB_REQUIRED_TEXT, reply_markup=subscription_keyboard(missing),
                               parse_mode="HTML")
        return False
    if not check_ad(user_id):
        await send_ad_prompt(chat_id)
        return False
    await on_gate_passed(user_id)
    return True


@dp.chat_join_request()
async def track_sponsor_join_request(event: ChatJoinRequest):
    """Yopiq homiy kanallarga yuborilgan kirish so'rovlarini qayd qiladi."""
    sp = find_active_sponsor_by_chat(event.chat.id)
    if not sp:
        return
    record_sponsor_join_request(sp["id"], event.from_user.id)
    SPONSOR_OK_CACHE[(sp["id"], event.from_user.id)] = time.time()


def admin_reply_panel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ADD_MOVIE), KeyboardButton(text=BTN_QUICK_IMPORT)],
            [KeyboardButton(text=BTN_DEL_MOVIE), KeyboardButton(text=BTN_ADD_HD)],
            [KeyboardButton(text=BTN_SERIES_MENU), KeyboardButton(text=BTN_PREMIUM_MENU)],
            [KeyboardButton(text=BTN_STATS), KeyboardButton(text=BTN_BROADCAST)],
            [KeyboardButton(text=BTN_AD), KeyboardButton(text=BTN_EDIT_CONTENT)],
            [KeyboardButton(text=BTN_TASK), KeyboardButton(text=BTN_SOURCES)],
            [KeyboardButton(text=BTN_SPONSORS), KeyboardButton(text=BTN_ANNOUNCE_CHANNELS)],
            [KeyboardButton(text=BTN_QUIZ_ADMIN), KeyboardButton(text=BTN_PROMO_ADMIN)],
            [KeyboardButton(text=BTN_PROMO_ADD_ADMIN), KeyboardButton(text=BTN_DAILY_DIGEST)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Admin panel"
    )


def series_reply_panel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ADD_SERIES), KeyboardButton(text=BTN_DEL_SERIES)],
            [KeyboardButton(text=BTN_ADD_EPISODE), KeyboardButton(text=BTN_DEL_EPISODE)],
            [KeyboardButton(text=BTN_ADD_SEASON), KeyboardButton(text=BTN_DEL_SEASON)],
            [KeyboardButton(text=BTN_BACK)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Serial bo'limi"
    )


def premium_reply_panel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_GRANT_PREMIUM), KeyboardButton(text=BTN_REVOKE_PREMIUM)],
            [KeyboardButton(text=BTN_CHECK_PREMIUM), KeyboardButton(text=BTN_TOGGLE_CONTENT)],
            [KeyboardButton(text=BTN_BACK)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Premium bo'limi"
    )


def _caption_with_badges(item: dict, kind: str) -> str:
    base = item.get("info") or ""
    badges = format_card_badges(item, get_rating_stats(kind, item["code"]))
    if badges:
        # Footer (kino kodi va bot manzili) doimo eng pastida qolishi uchun badgelarni undan yuqoriga qo'yamiz
        m = re.search(r"\n\n(?:🔢 Kino kodi:|🤖 Bot:)", base)
        if m:
            candidate = base[:m.start()].rstrip() + badges + base[m.start():]
        else:
            candidate = base + badges
        if len(candidate) <= 1024:
            return candidate
    return base


async def send_series_card(chat_id: int, code: str, user_id: int = None):
    series = get_series(code)
    if not series:
        await bot.send_message(chat_id, "❌ Bunday kodli serial topilmadi.")
        return
    kb = seasons_keyboard(
        code, series["seasons_count"], user_id=user_id,
        bot_username=BOT_USERNAME, title=series["title"], series=series,
    )
    caption = _caption_with_badges(series, "series")
    if series["poster_file_id"]:
        await bot.send_photo(chat_id, series["poster_file_id"], caption=caption,
                             parse_mode="HTML", reply_markup=kb)
    else:
        await bot.send_message(chat_id, caption, parse_mode="HTML", reply_markup=kb)


async def deliver_content_private(chat_id: int, code: str, user_id: int):
    movie = get_movie(code)
    if movie:
        if not can_access(user_id, movie["premium_level"]):
            await send_premium_offer(chat_id, user_id, locked=True, need_level=movie["premium_level"],
                                     item=movie, kind="movie")
            return
        await bot.send_video(
            chat_id=chat_id,
            video=movie["video_file_id"],
            caption=_caption_with_badges(movie, "movie"),
            parse_mode="HTML",
            protect_content=not can_forward(user_id, movie["premium_level"]),
            reply_markup=movie_keyboard(movie, user_id=user_id, bot_username=BOT_USERNAME)
        )
        increment_views("movie", code)
        record_watch(user_id, "movie", code)
        return
    series = get_series(code)
    if series:
        if not can_access(user_id, series["premium_level"]):
            await send_premium_offer(chat_id, user_id, locked=True, need_level=series["premium_level"],
                                     item=series, kind="series")
            return
        await send_series_card(chat_id, code, user_id=user_id)
        increment_views("series", code)
        record_watch(user_id, "series", code, 0, 0)
        return
    await bot.send_message(chat_id, "❌ Bunday kodli kino yoki serial topilmadi.")


SUB_REQUIRED_TEXT = (
    "🔔 <b>Botdan foydalanish uchun quyidagi kanallarga obuna bo'ling:</b>\n\n"
    "Obuna bo'lgach, pastdagi ✅ tugmasini bosing."
)


# ============ /start ============
@dp.message(CommandStart(deep_link=True))
async def start_deep_link(message: Message, command: CommandObject):
    args = command.args or ""
    if message.chat.type in ("group", "supergroup") and args == "kinogame":
        await group_kinogame_command(message)
        return
    if args.startswith("src_"):
        # Instagram (yoki boshqa) havolasi: faqat yangi foydalanuvchining manbasi yoziladi
        if add_user(message.from_user.id):
            name = args[4:].lower()
            if re.fullmatch(r"[a-z0-9_]{1,40}", name):
                record_source(message.from_user.id, name)
        await start_handler(message)
        return
    if args.startswith("ref_"):
        # do'st taklif havolasi: faqat yangi foydalanuvchi hisobga olinadi
        if add_user(message.from_user.id):
            try:
                record_referral(message.from_user.id, int(args[4:]))
            except ValueError:
                pass
        await start_handler(message)
        return
    if args.startswith("duel_"):
        add_user(message.from_user.id)
        if not await pass_gate(message.chat.id, message.from_user.id):
            return
        duel_code = args[5:].strip()
        await open_duel_for_user(message, message.from_user.id, duel_code)
        return
    if args.startswith("tr_"):
        add_user(message.from_user.id)
        tr_code = args[3:].strip()
        await send_trailer_by_code(message.chat.id, tr_code)
        return
    if args == "premium":
        add_user(message.from_user.id)
        await send_premium_offer(message.chat.id, message.from_user.id)
        return
    add_user(message.from_user.id)
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    await deliver_content_private(message.chat.id, command.args, message.from_user.id)


def _has_any_trailer(item: dict | None) -> bool:
    return bool(item and (item.get("trailer_video_file_id") or item.get("trailer_url")))


def announce_choice_keyboard(content_type: str, code: str, has_trailer: bool = False) -> InlineKeyboardMarkup:
    video_label = "🎥 Saqlangan qisqa video bilan" if has_trailer else "🎥 Video bilan"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=video_label, callback_data=f"announce_video:{content_type}:{code}")],
        [InlineKeyboardButton(text="🖼 Rasm bilan", callback_data=f"announce_photo:{content_type}:{code}")],
        [InlineKeyboardButton(text="🚫 Reklama qilinmasin", callback_data="announce_skip")],
    ])


@dp.message(CommandStart(), F.chat.type == "private")
async def start_handler(message: Message):
    user = message.from_user
    add_user(user.id)
    if is_admin(user.id):
        await message.answer("👑 Admin panel pastda doim ochiq turadi.", reply_markup=admin_reply_panel())
    else:
        await message.answer(
            "🎬 <b>UZFILM</b>ga xush kelibsiz!",
            parse_mode="HTML",
            reply_markup=compact_user_reply_panel(),
        )
    if not await pass_gate(message.chat.id, user.id):
        return
    await message.answer(
        dashboard_text(user.id),
        parse_mode="HTML",
        reply_markup=dashboard_keyboard(user.id),
    )


GROUP_KB_CLEARED: set[int] = set()


async def _clear_group_reply_keyboard(message: Message):
    """Guruhda botning pastki panel tugmachalari qolib ketgan bo'lsa tozalab tashlaydi."""
    try:
        tmp = await message.answer(
            "🎬 Kod yuboring (masalan: 1001).",
            reply_markup=ReplyKeyboardRemove(),
            disable_notification=True,
        )
        GROUP_KB_CLEARED.add(message.chat.id)
        await asyncio.sleep(0.3)
        await tmp.delete()
    except Exception:
        pass


@dp.message(
    F.chat.type.in_({"group", "supergroup"}),
    F.text.in_(ALL_PANEL_BUTTONS) | (F.text.startswith("/start")) | (F.text.startswith("/admin")),
)
async def ignore_and_clear_panel_in_group(message: Message):
    if message.text and message.text.startswith("/start") and "kinogame" in message.text:
        await group_kinogame_command(message)
        return
    await _clear_group_reply_keyboard(message)


@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: CallbackQuery):
    user_id = callback.from_user.id
    missing = await get_missing_sponsors(user_id, bypass_cache=True)
    if missing:
        try:
            await callback.message.edit_reply_markup(reply_markup=subscription_keyboard(missing))
        except Exception:
            pass
        names = ", ".join(sp["title"] for sp in missing[:3])
        await callback.answer(
            f"❌ Siz hali obuna bo'lmadingiz: {names}"[:195],
            show_alert=True,
        )
        return
    if check_ad(user_id):
        await on_gate_passed(user_id)
        await callback.message.edit_text(
            "✅ Rahmat! Endi botdan to'liq foydalanishingiz mumkin.\n\n🔢 Kod yuboring (masalan: 1001)."
        )
        await callback.message.answer(
            dashboard_text(user_id),
            parse_mode="HTML",
            reply_markup=dashboard_keyboard(user_id),
        )
        await callback.answer()
        return
    await callback.message.edit_text("✅ Kanallarga obuna tasdiqlandi!")
    await send_ad_prompt(callback.message.chat.id)
    await callback.answer()


# ============ KIRISH REKLAMASI (foydalanuvchi tomoni) ============
@dp.callback_query(F.data == "ad_open")
async def ad_open(callback: CallbackQuery):
    ad = get_ad()
    if not ad:
        await callback.answer("Reklama hozir yo'q. «Obunani tekshirish»ni bosing.", show_alert=True)
        return
    AD_OPENED[callback.from_user.id] = time.time()
    await callback.answer()
    await callback.message.answer(
        "💙 <b>Rahmat! Reklamani ochish tartibi:</b>\n\n"
        "1️⃣ «🔗 Reklama postiga o'tish» tugmasini bosing.\n"
        "2️⃣ Postdagi <b>«Batafsil»</b> tugmasini bosing.\n"
        f"3️⃣ Sahifada <b>{AD_MIN_SECONDS} soniya</b> kutib turing.\n"
        "4️⃣ Botga qaytib, «✅ Tasdiqlash» tugmasini bosing.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔗 Reklama postiga o'tish", url=ad["url"])],
            [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data="ad_confirm")],
        ])
    )


@dp.callback_query(F.data == "ad_confirm")
async def ad_confirm(callback: CallbackQuery):
    ad = get_ad()
    if not ad:
        await callback.answer("✅ Reklama talab qilinmaydi.", show_alert=True)
        return
    opened = AD_OPENED.get(callback.from_user.id)
    if opened is None:
        await callback.answer("⚠️ Avval reklama postiga o'ting.", show_alert=True)
        return
    left = int(AD_MIN_SECONDS - (time.time() - opened)) + 1
    if left > 0 and time.time() - opened < AD_MIN_SECONDS:
        await callback.answer(
            f"⏳ Reklamadan juda erta chiqdingiz. Yana {left} soniya reklamada qolishingiz kerak. "
            "Reklamaga qaytib, shuncha kuting va keyin «✅ Tasdiqlash»ni bosing.",
            show_alert=True
        )
        return
    mark_ad_passed(callback.from_user.id, ad["version"])
    AD_OPENED.pop(callback.from_user.id, None)
    await on_gate_passed(callback.from_user.id)
    await callback.message.edit_text(
        "✅ Katta rahmat! Qo'llab-quvvatlaganingiz uchun minnatdormiz 💙\n\n"
        "🔢 Endi kino yoki serial kodini yuboring (masalan: 1001)."
    )
    await callback.message.answer(
        dashboard_text(callback.from_user.id),
        parse_mode="HTML",
        reply_markup=dashboard_keyboard(callback.from_user.id),
    )
    await callback.answer()


# ============ KIRISH REKLAMASI (admin tomoni) ============
def ad_panel_text() -> str:
    ad = get_ad_settings()
    if not ad:
        return ("📣 <b>Majburiy reklama</b>\n\nHali reklama o'rnatilmagan. "
                "«🔗 Yangi reklama qo'yish» tugmasini bosib, havolani yuboring.")
    age = int(time.time()) - ad["updated_at"]
    status = "🟢 YOQILGAN" if ad["enabled"] else "🔴 O'CHIRILGAN"
    stale = ""
    if ad["enabled"] and age >= AD_REFRESH_SECONDS:
        stale = f"\n\n⏰ <b>{AD_REFRESH_SECONDS // 3600} soatdan oshdi — yangi reklama qo'ying!</b>"
    return (
        "📣 <b>Majburiy reklama</b>\n\n"
        f"Holat: {status}\n"
        f"Havola: <code>{escape(ad['url'])}</code>\n"
        f"O'rnatilgan: {fmt_time(ad['updated_at'])} ({age // 3600} soat {age % 3600 // 60} daqiqa oldin)\n"
        f"Shu reklamadan o'tganlar: <b>{count_ad_passed(ad['version'])}</b>{stale}"
    )


def ad_panel_keyboard() -> InlineKeyboardMarkup:
    ad = get_ad_settings()
    rows = [[InlineKeyboardButton(text="🔗 Yangi reklama qo'yish", callback_data="ad_new")]]
    if ad:
        toggle = "🔴 Majburiy reklamani o'chirish" if ad["enabled"] else "🟢 Majburiy reklamani yoqish"
        rows.append([InlineKeyboardButton(text=toggle, callback_data="ad_toggle")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == BTN_AD, F.chat.type == "private", default_state)
async def ad_admin_start(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(ad_panel_text(), parse_mode="HTML", reply_markup=ad_panel_keyboard())


@dp.callback_query(F.data == "ad_new")
async def ad_new(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await callback.message.answer(
        "🔗 Kanaldagi reklama postining havolasini yuboring (masalan: https://t.me/kanal/123).\n"
        "Bekor qilish: /restart"
    )
    await state.set_state(SetAd.waiting_url)


@dp.callback_query(F.data == "ad_toggle")
async def ad_toggle(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    ad = get_ad_settings()
    if not ad:
        await callback.answer("Avval reklama havolasini qo'shing.", show_alert=True)
        return
    new_flag = not ad["enabled"]
    set_ad_enabled(new_flag)
    try:
        await callback.message.edit_text(ad_panel_text(), parse_mode="HTML", reply_markup=ad_panel_keyboard())
    except Exception:
        pass
    await callback.answer("🟢 Majburiy reklama yoqildi" if new_flag else "🔴 Majburiy reklama o'chirildi")


@dp.message(SetAd.waiting_url)
async def ad_admin_save(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not text.startswith(("http://", "https://")):
        await message.answer("⚠️ Havola http:// yoki https:// bilan boshlanishi kerak (yoki /restart).")
        return
    version = set_ad(text)
    await state.clear()
    await message.answer(
        f"✅ Yangi reklama o'rnatildi va yoqildi (№{version}). "
        "Endi hamma kino ko'rishdan oldin uni qaytadan ochishi kerak.\n\n" + ad_panel_text(),
        parse_mode="HTML", reply_markup=ad_panel_keyboard()
    )


# ============ PREMIUM (foydalanuvchi tomoni) ============
@dp.message(Command("premium"), F.chat.type == "private")
async def premium_command(message: Message):
    await send_premium_offer(message.chat.id, message.from_user.id)


@dp.message(F.text == BTN_PREMIUM_USER, F.chat.type == "private", default_state)
async def premium_button(message: Message):
    await send_premium_offer(message.chat.id, message.from_user.id)


# ============ KARTA VA TELEGRAM STARS TO'LOVI ============
@dp.callback_query(F.data == "buy_premium")
async def buy_premium_menu(callback: CallbackQuery):
    await callback.answer()
    await send_premium_offer(callback.message.chat.id, callback.from_user.id)


@dp.callback_query(F.data.startswith("buy_plan:"))
async def buy_plan_choose_method(callback: CallbackQuery):
    try:
        days = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    ep = _effective_plan_prices(callback.from_user.id, days)
    if not ep:
        await callback.answer()
        return
    disc = ep["discount"]
    disc_line = (
        f"🔥 Promokod: <code>{escape(disc['code'])}</code> (<b>-{disc['percent']}%</b> chegirma qo'llandi!)\n\n"
        if disc else ""
    )
    price_line = (
        f"<s>{fmt_price(ep['orig_price'])}</s> → <b>{fmt_price(ep['price'])}</b>"
        if disc else f"<b>{fmt_price(ep['price'])}</b>"
    )
    await callback.answer()
    await show_screen(
        callback,
        f"{ep['emoji']} <b>{days} kunlik UZFILM PREMIUM</b>\n\n"
        f"{disc_line}"
        f"💳 Karta orqali: {price_line}\n"
        f"⭐ Telegram Stars: <b>{ep['stars']} ⭐</b> (darhol yoqiladi)\n"
        f"{TOKEN_EMOJI} Token bilan: <b>{ep['tokens']} {TOKEN_EMOJI}</b>\n\n"
        "Qulay to'lov usulini tanlang 👇",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"💳 Karta orqali ({fmt_price(ep['price'])})", callback_data=f"pay_card:{days}")],
            [InlineKeyboardButton(text=f"⭐ Telegram Stars ({ep['stars']} ⭐)", callback_data=f"pay_stars:{days}")],
            [InlineKeyboardButton(text=f"{TOKEN_EMOJI} Token bilan ({ep['tokens']} {TOKEN_EMOJI})", callback_data=f"tok_buy_days:{days}")],
            [InlineKeyboardButton(text="🎟 Promokod kiritish", callback_data="promo_enter")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="buy_premium")],
        ]),
    )


async def _start_card_payment(chat_id: int, user_id: int, days: int, state: FSMContext):
    ep = _effective_plan_prices(user_id, days)
    if not ep:
        return
    if count_pending_requests(user_id) > 0:
        await bot.send_message(
            chat_id,
            "⏳ Oldingi chekingiz hali tekshirilmoqda. Iltimos, admin javobini kuting."
        )
        return
    owner = f"👤 Karta egasi: <b>{CARD_OWNER}</b>\n" if CARD_OWNER else ""
    disc = ep["discount"]
    sum_str = (
        f"<s>{fmt_price(ep['orig_price'])}</s> → <b>{fmt_price(ep['price'])}</b> (-{disc['percent']}%)"
        if disc else f"<b>{fmt_price(ep['price'])}</b>"
    )
    await bot.send_message(
        chat_id,
        "💳 <b>Karta orqali to'lov</b>\n\n"
        f"💎 Tarif: <b>💎 Premium ({days} kun)</b>\n"
        f"💰 Summa: {sum_str}\n"
        f"🔢 Karta raqami: <code>{CARD_NUMBER}</code>\n"
        f"{owner}\n"
        "1️⃣ Yuqoridagi kartaga aynan shu summani o'tkazing.\n"
        "2️⃣ To'lov <b>chekining rasmini (skrinshot)</b> shu yerga yuboring.\n"
        "3️⃣ Admin tekshirib, premiumni yoqadi.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )
    await state.update_data(
        tier=1, days=days, amount=ep["price"],
        discount_code=disc["code"] if disc else None,
        discount_percent=disc["percent"] if disc else 0,
    )
    await state.set_state(PayReceipt.waiting_photo)


@dp.callback_query(F.data.startswith("pay_card:"))
async def pay_card_start(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    try:
        days = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        return
    await _start_card_payment(callback.message.chat.id, callback.from_user.id, days, state)


@dp.callback_query(F.data.startswith("buy_premium:"))
async def buy_premium(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await _start_card_payment(callback.message.chat.id, callback.from_user.id, PREMIUM_DAYS, state)


@dp.callback_query(F.data.startswith("pay_stars:"))
async def pay_stars_invoice(callback: CallbackQuery):
    try:
        days = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    ep = _effective_plan_prices(callback.from_user.id, days)
    if not ep:
        await callback.answer()
        return
    payload = f"prem_{days}_d" if ep["discount_percent"] else f"prem_{days}"
    desc = "Barcha kinolar, 1080p, forward/saqlash, cheksiz o'yinlar"
    if ep["discount_percent"]:
        desc += f" (-{ep['discount_percent']}% chegirma)"
    await callback.answer()
    try:
        await bot.send_invoice(
            chat_id=callback.message.chat.id,
            title=f"UZFILM Premium — {days} kun",
            description=desc,
            payload=payload,
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=f"{days} kunlik Premium", amount=ep["stars"])],
        )
    except Exception as e:
        print(f"Stars invoice xatosi: {e}")
        await callback.message.answer("⚠️ Hozir Telegram Stars orqali to'lov yaratib bo'lmadi. Karta orqali to'lashingiz mumkin.")


@dp.pre_checkout_query()
async def stars_pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await pre_checkout_query.answer(ok=True)


@dp.message(F.successful_payment)
async def stars_successful_payment(message: Message):
    sp = message.successful_payment
    days = days_from_payload(sp.invoice_payload)
    res = record_stars_payment(
        sp.telegram_payment_charge_id,
        message.from_user.id,
        sp.total_amount,
        days,
    )
    if not res:
        await message.answer("ℹ️ Bu to'lov allaqachon hisobga olingan.")
        return
    if (sp.invoice_payload or "").endswith("_d"):
        consume_active_discount(message.from_user.id)
    await message.answer(
        "🎉 <b>Telegram Stars to'lovi muvaffaqiyatli!</b>\n\n"
        f"💎 <b>{res['days']} kunlik Premium</b> faollashtirildi!\n"
        f"📅 Tugash vaqti: <b>{fmt_time(res['expires_at'])}</b>\n\n"
        "Endi barcha kinolar, 1080p, uzatish va cheksiz o'yinlar siz uchun ochiq!",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ]),
    )


@dp.callback_query(F.data == "usr_cancel")
async def user_inline_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("❌ Bekor qilindi")
    try:
        await callback.message.edit_text("❌ Jarayon bekor qilindi.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ]))
    except Exception:
        await callback.message.answer("❌ Jarayon bekor qilindi.")


@dp.callback_query(F.data == "terms_open")
async def terms_open_callback(callback: CallbackQuery):
    await callback.answer()
    await show_screen(callback, terms_text(), InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💎 Tariflarga qaytish", callback_data="buy_premium")],
        [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
    ]))


@dp.callback_query(F.data == "paysupport_open")
async def paysupport_open_callback(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(
        f"{PAYSUPPORT_MARKER}\n\n"
        "Muammoingizni shu xabarga javob (reply) qilib yozing: to'lov vaqti, summasi va nima bo'lganini "
        "bayon qiling. Admin ko'rib chiqadi.",
        reply_markup=ForceReply(input_field_placeholder="Muammoni yozing..."),
    )


@dp.message(Command("cancel"), PayReceipt.waiting_photo)
async def pay_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ To'lov bekor qilindi.")


@dp.message(PayReceipt.waiting_photo, F.photo)
async def pay_receipt(message: Message, state: FSMContext):
    user = message.from_user
    data = await state.get_data()
    days = int(data.get("days", PREMIUM_DAYS))
    plan = PREMIUM_PLANS.get(days, PREMIUM_PLANS[30])
    amount = int(data.get("amount") or plan["price"])
    discount_code = data.get("discount_code")
    discount_percent = int(data.get("discount_percent") or 0)
    if count_pending_requests(user.id) > 0:
        await state.clear()
        await message.answer("⏳ Oldingi chekingiz hali tekshirilmoqda. Iltimos, admin javobini kuting.")
        return
    file_id = message.photo[-1].file_id
    req_id = create_payment_request(
        user.id, file_id, 1, days=days,
        amount=amount, discount_code=discount_code, discount_percent=discount_percent,
    )
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Premium berish", callback_data=f"pay_ok:{req_id}"),
        InlineKeyboardButton(text="❌ Bermaslik", callback_data=f"pay_no:{req_id}"),
    ]])
    disc_txt = f" (🎟 {discount_code} -{discount_percent}%)" if discount_percent else ""
    caption = (
        "💳 Yangi to'lov cheki\n\n"
        f"👤 {user.full_name} (@{user.username or '—'})\n🆔 {user.id}\n"
        f"💎 Tarif: 💎 Premium — {fmt_price(amount)} / {days} kun{disc_txt}\n"
        f"🕒 {fmt_time(int(time.time()))}\n"
        f"№{req_id}"
    )
    delivered = 0
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_photo(admin_id, file_id, caption=caption, reply_markup=kb)
            delivered += 1
        except Exception as e:
            print(f"Chekni adminga yuborib bo'lmadi ({admin_id}): {e}")
    if delivered:
        await message.answer("✅ Chekingiz adminga yuborildi. Tasdiqlangach sizga xabar keladi.")
    else:
        reject_payment_request(req_id, "failed")
        await message.answer("⚠️ Hozir adminga yetkazib bo'lmadi. Keyinroq qayta urinib ko'ring.")


@dp.message(PayReceipt.waiting_photo)
async def pay_receipt_wrong(message: Message):
    await message.answer(
        "⚠️ Iltimos, to'lov chekining rasmini yuboring.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )


async def mark_request_message(callback: CallbackQuery, extra: str):
    try:
        await callback.message.edit_caption(
            caption=(callback.message.caption or "") + extra, reply_markup=None
        )
    except Exception as e:
        print(f"Chek xabarini yangilab bo'lmadi: {e}")


@dp.callback_query(F.data.startswith("pay_ok:"))
async def pay_approve(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Ruxsat yo'q.", show_alert=True)
        return
    req_id = int(callback.data.split(":")[1])
    result = approve_payment_request(req_id, PREMIUM_DAYS)
    if result is None:
        await callback.answer("ℹ️ Bu chek allaqachon ko'rib chiqilgan.", show_alert=True)
        await mark_request_message(callback, "\n\n(allaqachon ko'rib chiqilgan)")
        return
    label = tier_label(result["tier"])
    days = result.get("days", PREMIUM_DAYS)
    note = ""
    try:
        await bot.send_message(
            result["user_id"],
            "✅ To'lovingiz tasdiqlandi!\n\n"
            f"💎 {label} ({days} kun) faol: <b>{fmt_time(result['expires_at'])}</b> gacha.",
            parse_mode="HTML"
        )
    except Exception:
        note = " (foydalanuvchiga xabar yuborib bo'lmadi)"
    await mark_request_message(
        callback, f"\n\n✅ BERILDI ({days} kun) — {fmt_time(result['expires_at'])} gacha{note}"
    )
    await callback.answer("✅ Premium berildi")


@dp.callback_query(F.data.startswith("pay_no:"))
async def pay_reject(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("⛔ Ruxsat yo'q.", show_alert=True)
        return
    req_id = int(callback.data.split(":")[1])
    user_id = reject_payment_request(req_id)
    if user_id is None:
        await callback.answer("ℹ️ Bu chek allaqachon ko'rib chiqilgan.", show_alert=True)
        await mark_request_message(callback, "\n\n(allaqachon ko'rib chiqilgan)")
        return
    try:
        await bot.send_message(
            user_id,
            "❌ To'lovingiz tasdiqlanmadi.\n\nXato bo'lgan deb o'ylasangiz, murojaat qiling:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🆘 To'lov bo'yicha murojaat", callback_data="paysupport_open")],
            ]),
        )
    except Exception:
        pass
    await mark_request_message(callback, "\n\n❌ BERILMADI")
    await callback.answer("❌ Rad etildi")


# ============ TEKIN PREMIUM: reklama topshirig'i va do'st taklif qilish ============
def free_menu_text() -> str:
    return (
        f"🎁 <b>Tekin token yig'ish</b>\n\n"
        f"Topshiriqlarni bajarib <b>{TOKEN_NAME} {TOKEN_EMOJI}</b> yig'asiz. "
        f"1 {TOKEN_EMOJI} = <b>{fmt_price(TOKEN_VALUE_UZS)}</b>. "
        "To'plangan tokenlar bilan premium sotib olasiz.\n\n"
        "Tugmalar nima qilishi:\n\n"
        "📣 <b>«Reklama topshirig'i»</b> — hozirgi topshiriqni ochadi. Reklama postiga kirib, "
        f"«Batafsil»ni bosib {TASK_MIN_SECONDS} soniya kutasiz va «Bajardim»ni bosasiz — darrov "
        f"<b>+{TASK_REWARD_TOKENS} {TOKEN_EMOJI}</b> olasiz. Har bir topshiriqni 1 marta bajarish mumkin; "
        "yangi topshiriq qo'shilganda shu yerda paydo bo'ladi.\n\n"
        "👥 <b>«Do'st taklif qilish»</b> — shaxsiy havolangiz va natijangizni ko'rsatadi. "
        f"Har bir tasdiqlangan do'st uchun <b>+{REF_REWARD_TOKENS} {TOKEN_EMOJI}</b>. Do'st botga birinchi "
        "marta kirib, kanallarga obuna bo'lib va majburiy reklamadan o'tgach taklif hisoblanadi.\n\n"
        f"{TOKEN_EMOJI} <b>«Hamyonim»</b> — balansingizni, premium narxlarini (token bilan) ko'rsatadi "
        "va tokenlar evaziga premium sotib olish imkonini beradi.\n\n"
        "💎 <b>«Pullik tariflar»</b> — 7, 15 va 30 kunlik yagona Premium paketlari "
        "(karta yoki Telegram Stars orqali).\n\n"
        f"Premium bilan:\n{PREMIUM_BENEFITS}"
    )


def free_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"📣 Reklama topshirig'i (+{TASK_REWARD_TOKENS} {TOKEN_EMOJI})",
                              callback_data="task_open")],
        [InlineKeyboardButton(text=f"👥 Do'st taklif qilish (+{REF_REWARD_TOKENS} {TOKEN_EMOJI})",
                              callback_data="ref_open")],
        [InlineKeyboardButton(text=f"{TOKEN_EMOJI} Hamyonim", callback_data="wallet_open")],
        [InlineKeyboardButton(text="💎 Pullik tariflar", callback_data="buy_premium")],
        [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
    ])


def back_keyboard(extra=None) -> InlineKeyboardMarkup:
    rows = list(extra or [])
    rows.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data="free_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_screen(callback: CallbackQuery, text: str, kb: InlineKeyboardMarkup):
    try:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    except Exception:
        await callback.message.answer(text, parse_mode="HTML", reply_markup=kb)


@dp.message(Command("free"), F.chat.type == "private")
@dp.message(F.text == BTN_FREE, F.chat.type == "private", default_state)
async def free_menu(message: Message):
    await message.answer(free_menu_text(), parse_mode="HTML", reply_markup=free_menu_keyboard())


@dp.callback_query(F.data == "free_menu")
async def free_menu_back(callback: CallbackQuery):
    await callback.answer()
    await show_screen(callback, free_menu_text(), free_menu_keyboard())


# --- Reklama topshirig'i ---
@dp.callback_query(F.data == "task_open")
async def task_open(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    task = get_ad_task()
    more = [[InlineKeyboardButton(text="👥 Do'st taklif qilish", callback_data="ref_open")]]
    if not task:
        await show_screen(
            callback,
            "📭 <b>Reklama topshirig'i hozirda mavjud emas.</b>\n\n"
            "Yangi topshiriq qo'shilganda u shu yerda paydo bo'ladi — keyinroq qaytib ko'ring.\n"
            f"Hozircha do'st taklif qilib ham {TOKEN_EMOJI} yig'ishingiz mumkin 👇",
            back_keyboard(more)
        )
        return
    if has_done_task(user_id, task["version"]):
        await show_screen(
            callback,
            "✅ <b>Siz bu topshiriqni allaqachon bajargansiz.</b>\n\n"
            f"Yangi topshiriq qo'shilganda uni ham bajarib, yana {TOKEN_EMOJI} olishingiz mumkin.\n"
            f"Hozircha do'st taklif qilib ham {TOKEN_EMOJI} yig'ishingiz mumkin 👇",
            back_keyboard(more)
        )
        return
    TASK_OPENED[user_id] = time.time()
    await show_screen(
        callback,
        "📣 <b>Reklama topshirig'i</b>\n\n"
        f"Bajarsangiz <b>+{TASK_REWARD_TOKENS} {TOKEN_NAME} {TOKEN_EMOJI}</b> "
        f"(≈ {fmt_price(TASK_REWARD_TOKENS * TOKEN_VALUE_UZS)}) beriladi.\n\n"
        "1️⃣ «🔗 Reklama postiga o'tish» tugmasini bosing.\n"
        "2️⃣ Postdagi <b>«Batafsil»</b> tugmasini bosing.\n"
        f"3️⃣ Sahifada <b>{TASK_MIN_SECONDS} soniya</b> kutib turing.\n"
        "4️⃣ Botga qaytib, «✅ Bajardim» tugmasini bosing.",
        back_keyboard([
            [InlineKeyboardButton(text="🔗 Reklama postiga o'tish", url=task["url"])],
            [InlineKeyboardButton(text="✅ Bajardim", callback_data="task_done")],
        ])
    )


@dp.callback_query(F.data == "task_done")
async def task_done(callback: CallbackQuery):
    user_id = callback.from_user.id
    task = get_ad_task()
    if not task:
        await callback.answer("📭 Reklama topshirig'i hozirda mavjud emas.", show_alert=True)
        return
    if has_done_task(user_id, task["version"]):
        await callback.answer("✅ Siz bu topshiriqni allaqachon bajargansiz.", show_alert=True)
        return
    opened = TASK_OPENED.get(user_id)
    if opened is None:
        await callback.answer("⚠️ Avval reklama postiga o'ting.", show_alert=True)
        return
    elapsed = time.time() - opened
    if elapsed < TASK_MIN_SECONDS:
        left = int(TASK_MIN_SECONDS - elapsed) + 1
        await callback.answer(
            f"⏳ Reklamadan juda erta chiqdingiz. Yana {left} soniya reklamada qolishingiz kerak. "
            "Reklamaga qaytib, shuncha kuting va keyin «✅ Bajardim»ni bosing.",
            show_alert=True
        )
        return
    balance = complete_ad_task(user_id, task["version"], TASK_REWARD_TOKENS)
    if balance is None:
        await callback.answer("✅ Siz bu topshiriqni allaqachon bajargansiz.", show_alert=True)
        return
    TASK_OPENED.pop(user_id, None)
    await callback.answer("🎉 Topshiriq bajarildi!")
    await show_screen(
        callback,
        "🎉 <b>Topshiriq bajarildi!</b>\n\n"
        f"{TOKEN_EMOJI} Sizga <b>+{TASK_REWARD_TOKENS} {TOKEN_NAME}</b> berildi.\n"
        f"Balans: <b>{balance} {TOKEN_EMOJI}</b> (≈ {fmt_price(balance * TOKEN_VALUE_UZS)})",
        back_keyboard([[InlineKeyboardButton(text=f"{TOKEN_EMOJI} Hamyonim", callback_data="wallet_open")]])
    )


# --- Do'st taklif qilish ---
@dp.callback_query(F.data == "ref_open")
async def ref_open(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    link = f"https://t.me/{BOT_USERNAME}?start=ref_{user_id}"
    st = get_referral_stats(user_id)
    balance = get_tokens(user_id)
    share_url = f"https://t.me/share/url?url={quote(link)}&text={quote('🎬 Kino va seriallarni tekin tomosha qiling!')}"
    await show_screen(
        callback,
        "👥 <b>Do'st taklif qilish</b>\n\n"
        f"Sizning shaxsiy havolangiz:\n<code>{link}</code>\n\n"
        "<b>Qanday ishlaydi:</b>\n"
        "• Havolani do'stlaringizga yuborasiz.\n"
        "• Do'st havola orqali botga <b>birinchi marta</b> kirib, kanallarga obuna bo'lib va "
        "majburiy reklamadan o'tganda taklif hisoblanadi.\n"
        f"• Har bir tasdiqlangan do'st uchun sizga <b>+{REF_REWARD_TOKENS} {TOKEN_NAME} {TOKEN_EMOJI}</b> "
        f"(≈ {fmt_price(REF_REWARD_TOKENS * TOKEN_VALUE_UZS)}) beriladi.\n\n"
        "📊 <b>Sizning natijangiz:</b>\n"
        f"Taklif qilganlar: <b>{st['invited']}</b> ta\n"
        f"Tasdiqlanganlar: <b>{st['confirmed']}</b> ta\n"
        f"Shu orqali topilgan: <b>{st['confirmed'] * REF_REWARD_TOKENS} {TOKEN_EMOJI}</b>\n"
        f"Balans: <b>{balance} {TOKEN_EMOJI}</b>",
        back_keyboard([
            [InlineKeyboardButton(text="📤 Havolani ulashish", url=share_url)],
            [InlineKeyboardButton(text=f"{TOKEN_EMOJI} Hamyonim", callback_data="wallet_open")],
        ])
    )


# --- Hamyon: tokenlar bilan premium sotib olish ---
def wallet_text(user_id: int) -> str:
    balance = get_tokens(user_id)
    discount = get_active_discount(user_id)
    lines = []
    for days in PREMIUM_PLANS:
        ep = _effective_plan_prices(user_id, days)
        if ep["discount_percent"]:
            lines.append(
                f"{ep['emoji']} {days} kunlik Premium — "
                f"<s>{ep['orig_tokens']}</s> <b>{ep['tokens']} {TOKEN_EMOJI}</b> (-{ep['discount_percent']}%)"
            )
        else:
            lines.append(f"{ep['emoji']} {days} kunlik Premium — {ep['tokens']} {TOKEN_EMOJI}")
    prices = "\n".join(lines)
    disc_line = (
        f"🔥 <b>Faol promokod:</b> <code>{escape(discount['code'])}</code> (<b>-{discount['percent']}%</b> chegirma!)\n"
        if discount else ""
    )
    return (
        f"{TOKEN_EMOJI} <b>Mening hamyonim — {TOKEN_NAME}</b>\n\n"
        f"Balans: <b>{balance} {TOKEN_EMOJI}</b> (≈ {fmt_price(balance * TOKEN_VALUE_UZS)})\n"
        f"1 {TOKEN_EMOJI} = {fmt_price(TOKEN_VALUE_UZS)}\n"
        f"{disc_line}\n"
        "<b>Qanday topiladi:</b>\n"
        f"• 🎮 Kino-O'yinlar (Viktorina, Emoji, Duel, Sirli Quti): +1..+5 {TOKEN_EMOJI}\n"
        f"• 📣 Reklama topshirig'ini bajarish: +{TASK_REWARD_TOKENS} {TOKEN_EMOJI}\n"
        f"• 👥 Har bir tasdiqlangan do'st: +{REF_REWARD_TOKENS} {TOKEN_EMOJI}\n\n"
        f"<b>Premium narxlari:</b>\n"
        f"⚡ 1 kunlik Sinov — {TRIAL_DAY_TOKEN_COST} {TOKEN_EMOJI}\n"
        f"{prices}\n\n"
        "O'zingizga oling yoki do'stingizga sovg'a qiling "
        "(✅ — yetarli, 🔒 — token yetarli emas)."
    )


def wallet_keyboard(user_id: int) -> InlineKeyboardMarkup:
    balance = get_tokens(user_id)
    current = get_premium_tier(user_id)
    rows = []
    if current == 0:
        t_mark = "✅" if balance >= TRIAL_DAY_TOKEN_COST else "🔒"
        rows.append([InlineKeyboardButton(
            text=f"{t_mark} ⚡ 1 kunlik Sinov — {TRIAL_DAY_TOKEN_COST} {TOKEN_EMOJI}",
            callback_data="tok_trial",
        )])
    for days in PREMIUM_PLANS:
        ep = _effective_plan_prices(user_id, days)
        cost = ep["tokens"]
        mark = "✅" if balance >= cost else "🔒"
        suffix = f" (-{ep['discount_percent']}%)" if ep["discount_percent"] else ""
        rows.append([InlineKeyboardButton(
            text=f"{mark} {ep['emoji']} {days} kunlik Premium — {cost} {TOKEN_EMOJI}{suffix}",
            callback_data=f"tok_buy_days:{days}",
        )])
    rows.append([
        InlineKeyboardButton(text="🎁 Do'stga sovg'a", callback_data="gift_menu"),
        InlineKeyboardButton(text="🎟 Promokod", callback_data="promo_enter"),
    ])
    rows.append([
        InlineKeyboardButton(text="🎮 O'yinlar", callback_data="game_hub"),
        InlineKeyboardButton(text="📣 Topshiriq", callback_data="task_open"),
        InlineKeyboardButton(text="👥 Taklif", callback_data="ref_open"),
    ])
    rows.append([
        InlineKeyboardButton(text="⬅️ Orqaga", callback_data="free_menu"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(Command("wallet"), F.chat.type == "private")
@dp.message(F.text == BTN_WALLET, F.chat.type == "private", default_state)
async def wallet_command(message: Message):
    await message.answer(wallet_text(message.from_user.id), parse_mode="HTML",
                         reply_markup=wallet_keyboard(message.from_user.id))


@dp.callback_query(F.data == "wallet_open")
async def wallet_open(callback: CallbackQuery):
    await callback.answer()
    await show_screen(callback, wallet_text(callback.from_user.id), wallet_keyboard(callback.from_user.id))


def parse_tier(data: str):
    try:
        tier = int(data.split(":")[1])
    except (IndexError, ValueError):
        return None
    return tier if tier in PREMIUM_TIERS else None


@dp.callback_query(F.data.startswith("tok_buy_days:"))
async def tok_buy_days(callback: CallbackQuery):
    user_id = callback.from_user.id
    try:
        days = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    ep = _effective_plan_prices(user_id, days)
    if not ep:
        await callback.answer()
        return
    cost = ep["tokens"]
    balance = get_tokens(user_id)
    if balance < cost:
        await callback.answer(
            f"🔒 Token yetarli emas. Kerak: {cost} {TOKEN_EMOJI}, sizda: {balance} {TOKEN_EMOJI}. "
            "O'yin o'ynab yoki do'st taklif qilib toping.",
            show_alert=True,
        )
        return
    await callback.answer()
    note = "Muddat amaldagi obunangizga qo'shiladi." if get_premium_tier(user_id) > 0 else ""
    price_txt = (
        f"<s>{ep['orig_tokens']}</s> <b>{cost} {TOKEN_EMOJI}</b> (-{ep['discount_percent']}%)"
        if ep["discount_percent"] else f"<b>{cost} {TOKEN_EMOJI}</b>"
    )
    await show_screen(
        callback,
        f"{TOKEN_EMOJI} <b>Tokenlar bilan sotib olish</b>\n\n"
        f"Paket: <b>💎 {days} kunlik Premium</b>\n"
        f"Narxi: {price_txt}\n"
        f"Balans: {balance} {TOKEN_EMOJI} → {balance - cost} {TOKEN_EMOJI}\n"
        f"{note}\n\nTasdiqlaysizmi?",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Ha, sotib olish", callback_data=f"tok_ok_days:{days}")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="wallet_open")],
        ]),
    )


@dp.callback_query(F.data.startswith("tok_ok_days:"))
async def tok_confirm_days(callback: CallbackQuery):
    user_id = callback.from_user.id
    try:
        days = int(callback.data.split(":")[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    ep = _effective_plan_prices(user_id, days)
    if not ep:
        await callback.answer()
        return
    cost = ep["tokens"]
    result = spend_tokens_for_premium(user_id, cost, days, 1, consume_discount=bool(ep["discount_percent"]))
    if result is None:
        await callback.answer(f"🔒 Token yetarli emas (kerak: {cost} {TOKEN_EMOJI}).", show_alert=True)
        return
    await callback.answer("✅ Premium yoqildi!")
    await show_screen(
        callback,
        "✅ <b>Premium sotib olindi!</b>\n\n"
        f"💎 <b>{days} kunlik Premium</b> faol: <b>{fmt_time(result['expires_at'])}</b> gacha.\n"
        f"Qolgan balans: <b>{result['balance']} {TOKEN_EMOJI}</b>",
        back_keyboard([[InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")]]),
    )


@dp.callback_query(F.data.startswith("tok_buy:"))
async def tok_buy(callback: CallbackQuery):
    user_id = callback.from_user.id
    tier = parse_tier(callback.data)
    if tier is None:
        await callback.answer()
        return
    current = get_premium_tier(user_id)
    if tier < current:
        await callback.answer(f"ℹ️ Sizda {tier_label(current)} faol. Pastroq tarifni olish shart emas.",
                              show_alert=True)
        return
    cost = token_cost(tier)
    balance = get_tokens(user_id)
    if balance < cost:
        await callback.answer(
            f"🔒 Token yetarli emas. Kerak: {cost} {TOKEN_EMOJI}, sizda: {balance} {TOKEN_EMOJI} "
            f"(yana {cost - balance} {TOKEN_EMOJI} kerak). Topshiriq bajarib yoki do'st taklif qilib toping.",
            show_alert=True
        )
        return
    await callback.answer()
    if current == tier:
        note = "Muddat amaldagisiga qo'shiladi."
    elif current:
        note = "Yuqoriroq tarifga o'tasiz: yangi muddat bugundan boshlanadi."
    else:
        note = ""
    await show_screen(
        callback,
        f"{TOKEN_EMOJI} <b>Tokenlar bilan sotib olish</b>\n\n"
        f"Tarif: <b>{tier_label(tier)}</b> ({PREMIUM_DAYS} kun)\n"
        f"Narxi: <b>{cost} {TOKEN_EMOJI}</b>\n"
        f"Balans: {balance} {TOKEN_EMOJI} → {balance - cost} {TOKEN_EMOJI}\n"
        f"{note}\n\nTasdiqlaysizmi?",
        InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Ha, sotib olish", callback_data=f"tok_ok:{tier}")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="wallet_open")],
        ])
    )


@dp.callback_query(F.data.startswith("tok_ok:"))
async def tok_confirm(callback: CallbackQuery):
    user_id = callback.from_user.id
    tier = parse_tier(callback.data)
    if tier is None:
        await callback.answer()
        return
    current = get_premium_tier(user_id)
    if tier < current:
        await callback.answer(f"ℹ️ Sizda {tier_label(current)} faol. Pastroq tarifni olish shart emas.",
                              show_alert=True)
        return
    result = spend_tokens_for_premium(user_id, token_cost(tier), PREMIUM_DAYS, tier)
    if result is None:
        await callback.answer(f"🔒 Token yetarli emas (kerak: {token_cost(tier)} {TOKEN_EMOJI}).", show_alert=True)
        return
    await callback.answer("✅ Premium yoqildi!")
    await show_screen(
        callback,
        "✅ <b>Premium sotib olindi!</b>\n\n"
        f"💎 {tier_label(result['tier'])} faol: <b>{fmt_time(result['expires_at'])}</b> gacha.\n"
        f"Qolgan balans: <b>{result['balance']} {TOKEN_EMOJI}</b>",
        back_keyboard()
    )


@dp.callback_query(F.data == "tok_trial")
async def tok_trial(callback: CallbackQuery):
    user_id = callback.from_user.id
    if get_premium_tier(user_id) > 0:
        await callback.answer("ℹ️ Sizda allaqachon Premium faol.", show_alert=True)
        return
    result = spend_tokens_for_premium(user_id, TRIAL_DAY_TOKEN_COST, 1, 1)
    if result is None:
        await callback.answer(
            f"🔒 Token yetarli emas (kerak: {TRIAL_DAY_TOKEN_COST} {TOKEN_EMOJI}). O'yin o'ynab token yig'ing!",
            show_alert=True,
        )
        return
    await callback.answer("⚡ 1 kunlik Premium yoqildi!")
    await show_screen(
        callback,
        "⚡ <b>1 kunlik Standart Premium yoqildi!</b>\n\n"
        f"💎 Faol: <b>{fmt_time(result['expires_at'])}</b> gacha.\n"
        f"Qolgan balans: <b>{result['balance']} {TOKEN_EMOJI}</b>\n\n"
        "Endi cheksiz o'yinlar, 2x token va VIP kinolarni sinab ko'ring!",
        back_keyboard([
            [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
        ]),
    )


# --- Admin: reklama topshirig'ini boshqarish ---
def task_panel_text() -> str:
    task = get_ad_task_settings()
    if not task:
        return ("🎯 <b>Reklama topshirig'i</b>\n\nHozir topshiriq yo'q. Obunachilarga "
                "«Reklama topshirig'i hozirda mavjud emas» deb ko'rinadi.\n\n"
                "«🔗 Yangi topshiriq qo'shish» tugmasini bosib, reklama postining havolasini yuboring.")
    status = "🟢 FAOL" if task["active"] else "🔴 O'CHIRILGAN (obunachilarga «mavjud emas» deb ko'rinadi)"
    return (
        "🎯 <b>Reklama topshirig'i</b>\n\n"
        f"Holat: {status}\n"
        f"Havola: <code>{escape(task['url'])}</code>\n"
        f"Qo'shilgan: {fmt_time(task['updated_at'])}\n"
        f"Bajarganlar: <b>{count_task_done(task['version'])}</b>\n"
        f"Mukofot: {TASK_REWARD_TOKENS} {TOKEN_EMOJI} {TOKEN_NAME}"
    )


def task_panel_keyboard() -> InlineKeyboardMarkup:
    task = get_ad_task_settings()
    rows = [[InlineKeyboardButton(text="🔗 Yangi topshiriq qo'shish", callback_data="task_new")]]
    if task and task["active"]:
        rows.append([InlineKeyboardButton(text="🗑 Topshiriqni o'chirish", callback_data="task_off")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == BTN_TASK, F.chat.type == "private", default_state)
async def task_admin_start(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(task_panel_text(), parse_mode="HTML", reply_markup=task_panel_keyboard())


@dp.callback_query(F.data == "task_new")
async def task_admin_new(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await callback.message.answer(
        "🔗 Reklama postining havolasini yuboring (masalan: https://t.me/kanal/123).\n"
        "Bekor qilish: /restart"
    )
    await state.set_state(SetTask.waiting_url)


@dp.callback_query(F.data == "task_off")
async def task_admin_off(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    deactivate_ad_task()
    try:
        await callback.message.edit_text(task_panel_text(), parse_mode="HTML", reply_markup=task_panel_keyboard())
    except Exception:
        pass
    await callback.answer("🗑 Topshiriq o'chirildi")


@dp.message(SetTask.waiting_url)
async def task_admin_save(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not text.startswith(("http://", "https://")):
        await message.answer("⚠️ Havola http:// yoki https:// bilan boshlanishi kerak (yoki /restart).")
        return
    version = set_ad_task(text)
    await state.clear()
    await message.answer(
        f"✅ Yangi topshiriq qo'shildi (№{version}). Obunachilar «🎁 Tekin premium» bo'limida uni bajarib, token olishi mumkin.\n\n"
        + task_panel_text(),
        parse_mode="HTML", reply_markup=task_panel_keyboard()
    )


# ============ TAKLIF / SHIKOYAT / BUYURTMA ============
FEEDBACK_COOLDOWN = 30     # soniya: bir foydalanuvchi ketma-ket yoza olmaydi
LAST_REQUEST = {}          # {user_id: vaqt}
MAX_REQUEST_TEXT = 3500


def user_header(user) -> str:
    tier = get_premium_tier(user.id)
    premium = tier_label(tier) if tier else "yo'q"
    username = f"@{escape(user.username)}" if user.username else "—"
    return (
        f"👤 {escape(user.full_name)} ({username})\n"
        f"🆔 <code>{user.id}</code>\n"
        f"💎 Premium: {premium}\n"
        f"🕒 {fmt_time(int(time.time()))}"
    )


def request_keyboard(req_id: int, user_id: int, kind: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="↩️ Javob yozish", callback_data=f"rq_reply:{user_id}")]]
    if kind == "order":
        rows.insert(0, [InlineKeyboardButton(text="✅ Bajarildi deb xabar berish",
                                             callback_data=f"rq_done:{req_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def deliver_request(message: Message, kind: str, title: str) -> int:
    """Foydalanuvchi xabarini adminlarga yetkazadi. Yetkazilgan adminlar sonini qaytaradi."""
    user = message.from_user
    text = message.text or message.caption or ""
    content_type = getattr(message.content_type, "value", message.content_type)
    req_id = create_request(user.id, kind, text[:MAX_REQUEST_TEXT] or f"({content_type})")
    header = f"{title}\n\n{user_header(user)}"
    if message.text:
        header += f"\n\n{escape(message.text[:MAX_REQUEST_TEXT])}"
    kb = request_keyboard(req_id, user.id, kind)
    delivered = 0
    for admin_id in ADMIN_IDS:
        try:
            head = await bot.send_message(admin_id, header, parse_mode="HTML", reply_markup=kb)
            if not message.text:
                await message.copy_to(admin_id, reply_to_message_id=head.message_id)
            delivered += 1
        except Exception as e:
            print(f"Xabarni adminga yetkazib bo'lmadi ({admin_id}): {e}")
    return delivered


def request_throttled(user_id: int) -> int:
    """Kutish kerak bo'lsa, qolgan soniyalarni qaytaradi (aks holda 0)."""
    last = LAST_REQUEST.get(user_id, 0)
    left = FEEDBACK_COOLDOWN - (time.time() - last)
    return int(left) + 1 if left > 0 else 0


@dp.message(Command("cancel"), StateFilter(Feedback.waiting_message, PremiumOrder.waiting_message))
async def request_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Bekor qilindi.")


# --- Taklif / shikoyat (hamma uchun) ---
async def begin_feedback(chat_id: int, state: FSMContext):
    await bot.send_message(
        chat_id,
        "📨 <b>Taklif, shikoyat yoki savol</b>\n\n"
        "Yozganingiz to'g'ridan-to'g'ri adminga yetkaziladi. "
        "Xabaringizni yuboring (matn, rasm yoki video):",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )
    await state.set_state(Feedback.waiting_message)


@dp.message(F.text == BTN_FEEDBACK, F.chat.type == "private", default_state)
async def feedback_start(message: Message, state: FSMContext):
    await begin_feedback(message.chat.id, state)


@dp.message(Feedback.waiting_message)
async def feedback_receive(message: Message, state: FSMContext):
    if message.text and message.text.startswith("/"):
        await message.answer(
            "⚠️ Bu buyruq. Oddiy xabar yozing.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
            ]),
        )
        return
    wait = request_throttled(message.from_user.id)
    if wait:
        await message.answer(f"⏳ Iltimos, {wait} soniyadan keyin qayta yuboring.")
        return
    LAST_REQUEST[message.from_user.id] = time.time()
    await state.clear()
    delivered = await deliver_request(message, "feedback", "📩 <b>Yangi xabar (taklif / shikoyat)</b>")
    if delivered:
        await message.answer("✅ Xabaringiz adminga yuborildi. Rahmat! Kerak bo'lsa, admin sizga shu yerda javob beradi.")
    else:
        await message.answer("⚠️ Hozir adminga yetkazib bo'lmadi. Keyinroq qayta urinib ko'ring.")


# --- Premium kino buyurtma (faqat premium obunachilar) ---
async def begin_premium_order(chat_id: int, user_id: int, state: FSMContext):
    if not (is_admin(user_id) or get_premium_tier(user_id) >= 1):
        await send_premium_offer(
            chat_id, user_id,
            note="⭐ <b>Kino buyurtma qilish premium obunachilar uchun.</b>\n\n"
                 "Istalgan turdagi premium bor obunachi kino yoki serialni buyurtma qila oladi — "
                 "admin buyurtmangizni alohida ko'rib, botga qo'shadi.\n\n"
        )
        return
    await bot.send_message(
        chat_id,
        "⭐ <b>Premium kino buyurtma</b>\n\n"
        "Qaysi kino yoki serialni ko'rmoqchisiz? Nomi, yili va tilini yozing (rasm ham yuborishingiz mumkin).\n\n"
        "Buyurtmangiz adminga alohida yetkaziladi, kino qo'shilganda sizga xabar beramiz.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )
    await state.set_state(PremiumOrder.waiting_message)


@dp.message(F.text == BTN_PREMIUM_ORDER, F.chat.type == "private", default_state)
async def premium_order_start(message: Message, state: FSMContext):
    await begin_premium_order(message.chat.id, message.from_user.id, state)


@dp.message(PremiumOrder.waiting_message)
async def premium_order_receive(message: Message, state: FSMContext):
    user_id = message.from_user.id
    if message.text and message.text.startswith("/"):
        await message.answer(
            "⚠️ Bu buyruq. Kino nomini yozing.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
            ]),
        )
        return
    if not (is_admin(user_id) or get_premium_tier(user_id) >= 1):
        await state.clear()
        await message.answer(
            "⌛ Premiumingiz muddati tugagan. Buyurtma berish uchun premiumni yangilang:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="💎 Premium olish", callback_data="buy_premium")],
            ]),
        )
        return
    wait = request_throttled(user_id)
    if wait:
        await message.answer(f"⏳ Iltimos, {wait} soniyadan keyin qayta yuboring.")
        return
    LAST_REQUEST[user_id] = time.time()
    await state.clear()
    delivered = await deliver_request(message, "order", "🔥 <b>VIP KINO BUYURTMA (USTUVOR)</b>")
    if delivered:
        await message.answer("✅ Buyurtmangiz adminga yuborildi. Kino qo'shilganda sizga xabar beramiz.")
    else:
        await message.answer("⚠️ Hozir adminga yetkazib bo'lmadi. Keyinroq qayta urinib ko'ring.")


# --- Admin: javob yozish va buyurtmani yopish ---
@dp.callback_query(F.data.startswith("rq_reply:"))
async def request_reply_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    target = int(callback.data.split(":")[1])
    await state.update_data(reply_to=target)
    await state.set_state(AdminReply.waiting_text)
    await callback.message.answer(
        f"✍️ <code>{target}</code> ga javobingizni yozing (matn, rasm yoki video).\nBekor qilish: /restart",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(AdminReply.waiting_text)
async def request_reply_send(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    if message.text and message.text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    data = await state.get_data()
    target = data["reply_to"]
    await state.clear()
    try:
        await bot.send_message(target, "📩 <b>Admin javobi:</b>", parse_mode="HTML")
        await message.copy_to(target)
        await message.answer("✅ Javob yuborildi.")
    except Exception:
        await message.answer("⚠️ Foydalanuvchiga yuborib bo'lmadi (u botni bloklagan bo'lishi mumkin).")


@dp.callback_query(F.data.startswith("rq_done:"))
async def request_done(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    req_id = int(callback.data.split(":")[1])
    user_id = finish_request(req_id)
    if user_id is None:
        await callback.answer("ℹ️ Bu buyurtma allaqachon bajarilgan deb belgilangan.", show_alert=True)
        return
    note = ""
    try:
        await bot.send_message(
            user_id,
            "✅ <b>VIP buyurtmangiz bajarildi!</b>\n\n"
            "So'ragan kino yoki serialingiz botga qo'shildi. Qidiruv tugmasidan nomini yozib darhol tomosha qilishingiz mumkin!",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
            ]),
        )
    except Exception:
        note = " (foydalanuvchiga xabar yuborib bo'lmadi)"
    try:
        await callback.message.edit_text(
            callback.message.html_text + f"\n\n✅ <b>BAJARILDI</b>{note}",
            parse_mode="HTML",
            reply_markup=request_keyboard(req_id, user_id, "feedback")
        )
    except Exception:
        pass
    await callback.answer("✅ Foydalanuvchiga xabar yuborildi")


# ============ /start TUSHUNTIRISHI OSTIDAGI TUGMALAR (obuna va reklamasiz ham ishlaydi) ============
@dp.callback_query(F.data == "w_free")
async def welcome_free(callback: CallbackQuery):
    await callback.answer()
    await show_screen(callback, free_menu_text(), free_menu_keyboard())


@dp.callback_query(F.data == "w_wallet")
async def welcome_wallet(callback: CallbackQuery):
    await callback.answer()
    user_id = callback.from_user.id
    await show_screen(callback, wallet_text(user_id), wallet_keyboard(user_id))


@dp.callback_query(F.data == "w_feedback")
async def welcome_feedback(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await begin_feedback(callback.message.chat.id, state)


@dp.callback_query(F.data == "w_porder")
async def welcome_premium_order(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await begin_premium_order(callback.message.chat.id, callback.from_user.id, state)


# ============ ADMIN: MANBALAR STATISTIKASI (Instagram) ============
def source_link(name: str) -> str:
    return f"https://t.me/{BOT_USERNAME}?start=src_{name}"


def sources_text() -> str:
    stats = get_source_stats()
    lines = []
    for r in stats:
        lines.append(
            f"📌 <b>{r['source']}</b>\n"
            f"   Qo'shilgan: <b>{r['joined']}</b> (oxirgi 24 soatda: {r['last_day']})\n"
            f"   Obuna va reklamadan o'tgan: {r['passed']}\n"
            f"   Faol (botni bloklamagan): {r['active']}\n"
            f"   Hozir premium: {r['premium']}"
        )
    body = "\n\n".join(lines) if lines else "Hali hech kim manba havolasi orqali kirmagan."
    other = count_users_without_source()
    return (
        "🔗 <b>Manbalar statistikasi</b>\n\n"
        f"{body}\n\n"
        f"Manbasiz (eski yoki oddiy havola): <b>{other}</b>\n\n"
        "<b>Havolalar:</b> har bir manba uchun alohida havola qo'ying:\n"
        f"📸 1-instagram: <code>{source_link('insta1')}</code>\n"
        f"📸 2-instagram: <code>{source_link('insta2')}</code>\n"
        f"▶️ YouTube: <code>{source_link('youtube')}</code>\n\n"
        "Boshqa nom kerak bo'lsa, «➕ Yangi manba havolasi» tugmasini bosing.\n"
        "Eslatma: odam botda «Start» tugmasini bosganda hisoblanadi; faqat havolani bosib, "
        "Start bosmaganlar ko'rinmaydi."
    )


def sources_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Yangi manba havolasi", callback_data="src_new")],
        [InlineKeyboardButton(text="🔄 Yangilash", callback_data="src_refresh")],
    ])


@dp.message(F.text == BTN_SOURCES, F.chat.type == "private", default_state)
async def sources_open(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(sources_text(), parse_mode="HTML", reply_markup=sources_keyboard())


@dp.callback_query(F.data == "src_refresh")
async def sources_refresh(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    try:
        await callback.message.edit_text(sources_text(), parse_mode="HTML", reply_markup=sources_keyboard())
    except Exception:
        pass
    await callback.answer("🔄 Yangilandi")


@dp.callback_query(F.data == "src_new")
async def sources_new(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await callback.message.answer(
        "✍️ Manba nomini yozing (faqat lotin harflari, raqam va _ ; masalan: insta1, tiktok, reklama_kanal).\n"
        "Bekor qilish: /restart"
    )
    await state.set_state(SourceName.waiting_name)


@dp.message(SourceName.waiting_name)
async def sources_new_name(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    name = text.lower()
    if not re.fullmatch(r"[a-z0-9_]{1,40}", name):
        await message.answer("⚠️ Faqat lotin harflari, raqam va _ ishlating (40 belgigacha). Qayta yozing (yoki /restart):")
        return
    await state.clear()
    await message.answer(
        f"✅ <b>{name}</b> uchun havola:\n<code>{source_link(name)}</code>\n\n"
        "Shu havolani Instagram profilingizga yoki postingizga qo'ying. "
        "Statistikani «🔗 Manbalar (Instagram)» tugmasidan ko'rasiz.",
        parse_mode="HTML"
    )


# ============ ADMIN: HOMIY KANALLAR (pullik obunachi qo'shish) ============
def sponsors_text() -> str:
    active = get_active_sponsors()
    lines = []
    for i, sp in enumerate(active, start=1):
        st = get_sponsor_stats(sp["id"])
        goal = f"{sp['target']} ta" if sp["target"] else "cheksiz"
        uname = f" (@{sp['username']})" if sp["username"] else ""
        lines.append(
            f"{i}. <b>{escape(sp['title'])}</b>{uname}\n"
            f"   🎯 Maqsad: {goal}\n"
            f"   ✅ Bot orqali obuna bo'lganlar: <b>{st['joined']}</b>\n"
            f"   👀 Ko'rilganlar: {st['seen']} (oldindan a'zo: {st['already']}, "
            f"hali obuna bo'lmagan: {st['pending']})\n"
            f"   🕒 Qo'shilgan: {fmt_time(sp['added_at'])}"
        )
    body = "\n\n".join(lines) if lines else "Hozir majburiy obunada homiy kanal/guruh yo'q."
    done = get_recent_finished_sponsors(5)
    done_text = ""
    if done:
        done_lines = []
        for sp in done:
            st = get_sponsor_stats(sp["id"])
            when = fmt_time(sp["finished_at"]) if sp["finished_at"] else "—"
            done_lines.append(f"• {escape(sp['title'])}: <b>{st['joined']}</b> ta obuna ({when} gacha)")
        done_text = "\n\n<b>Tugatilganlar (oxirgi 5 ta):</b>\n" + "\n".join(done_lines)
    return (
        "📢 <b>Homiy kanallar</b>\n\n"
        f"{body}{done_text}\n\n"
        "ℹ️ <b>Qanday hisoblanadi:</b> odam homiy kanalga <b>a'zo bo'lmagan</b> holda botga kirib, keyin "
        "obuna bo'lib o'tsa, «bot orqali obuna bo'lgan» deb bir marta hisoblanadi. Kanalga oldindan a'zo "
        "bo'lganlar hisobga olinmaydi.\n"
        "Bot homiy kanal/guruhda <b>admin</b> bo'lishi shart."
    )


def sponsors_keyboard() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="➕ Kanal / guruh qo'shish", callback_data="sp_add")]]
    for sp in get_active_sponsors():
        rows.append([InlineKeyboardButton(text=f"🗑 Olib tashlash: {sp['title']}"[:60],
                                          callback_data=f"sp_del:{sp['id']}")])
    rows.append([InlineKeyboardButton(text="🔄 Yangilash", callback_data="sp_refresh")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == BTN_SPONSORS, F.chat.type == "private", default_state)
async def sponsors_open(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(sponsors_text(), parse_mode="HTML", reply_markup=sponsors_keyboard())


@dp.callback_query(F.data == "sp_refresh")
async def sponsors_refresh(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    try:
        await callback.message.edit_text(sponsors_text(), parse_mode="HTML", reply_markup=sponsors_keyboard())
    except Exception:
        pass
    await callback.answer("🔄 Yangilandi")


@dp.callback_query(F.data == "sp_add")
async def sponsor_add_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await callback.message.answer(
        "➕ <b>Homiy kanal / guruh qo'shish</b>\n\n"
        "Avval botni o'sha kanal/guruhga <b>admin</b> qiling. Keyin quyidagilardan birini yuboring:\n"
        "• <code>@kanal_nomi</code> yoki <code>https://t.me/kanal_nomi</code>\n"
        "• kanal/guruh ID si (masalan: <code>-1001234567890</code>)\n"
        "• yoki o'sha kanaldan birorta xabarni shu yerga <b>forward</b> qiling (yopiq kanallar uchun)\n\n"
        "Bekor qilish: /restart",
        parse_mode="HTML"
    )
    await state.set_state(SponsorAdd.waiting_chat)


@dp.message(SponsorAdd.waiting_chat)
async def sponsor_add_chat(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    ref = None
    origin = getattr(message, "forward_origin", None)
    fchat = getattr(origin, "chat", None) if origin else None
    if fchat is None:
        fchat = getattr(message, "forward_from_chat", None)
    if fchat is not None:
        ref = fchat.id
    elif text:
        m = re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{4,})/?$", text)
        if m:
            ref = "@" + m.group(1)
        elif re.fullmatch(r"-?\d{6,}", text):
            ref = int(text)
        elif re.fullmatch(r"@?[A-Za-z0-9_]{4,}", text):
            ref = "@" + text.lstrip("@")
    if ref is None:
        await message.answer(
            "⚠️ Tushunmadim. @nom, https://t.me/nom, ID yoki forward qilingan xabar yuboring "
            "(yopiq kanal havolasi bo'lsa — undan xabar forward qiling). Yoki /restart."
        )
        return
    try:
        chat = await bot.get_chat(ref)
    except Exception:
        await message.answer("❌ Kanal/guruh topilmadi. Bot u yerda borligini tekshiring va qayta yuboring (yoki /restart).")
        return
    try:
        me = await bot.get_me()
        bm = await bot.get_chat_member(chat.id, me.id)
        bot_is_admin = bm.status in ("administrator", "creator")
    except Exception:
        bot_is_admin = False
    if not bot_is_admin:
        await message.answer(
            f"⚠️ Bot <b>{escape(chat.title or str(chat.id))}</b> da admin emas, shuning uchun a'zolikni tekshira olmaydi. "
            "Botni admin qiling va qayta yuboring (yoki /restart).",
            parse_mode="HTML"
        )
        return
    if find_active_sponsor_by_chat(chat.id):
        await state.clear()
        await message.answer("ℹ️ Bu kanal/guruh allaqachon majburiy obunada.")
        return
    url = f"https://t.me/{chat.username}" if chat.username else getattr(chat, "invite_link", None)
    await state.update_data(chat_id=chat.id, title=chat.title or str(chat.id), username=chat.username, url=url)
    if url:
        await message.answer(
            f"✅ <b>{escape(chat.title or '')}</b> topildi.\n\n"
            "🎯 Nechta obunachi kerak? Son yozing (0 — cheksiz). Maqsadga yetganda kanal majburiy obunadan "
            "avtomatik olib tashlanadi.",
            parse_mode="HTML"
        )
        await state.set_state(SponsorAdd.waiting_target)
    else:
        await message.answer("🔗 Bu yopiq kanal/guruh. Taklif havolasini yuboring (https://t.me/+...):")
        await state.set_state(SponsorAdd.waiting_url)


@dp.message(SponsorAdd.waiting_url)
async def sponsor_add_url(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not text.startswith(("https://t.me/", "http://t.me/")):
        await message.answer("⚠️ Havola https://t.me/ bilan boshlanishi kerak (yoki /restart).")
        return
    await state.update_data(url=text)
    await message.answer(
        "🎯 Nechta obunachi kerak? Son yozing (0 — cheksiz). Maqsadga yetganda kanal majburiy obunadan "
        "avtomatik olib tashlanadi."
    )
    await state.set_state(SponsorAdd.waiting_target)


@dp.message(SponsorAdd.waiting_target)
async def sponsor_add_target(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not text.isdigit():
        await message.answer("⚠️ Faqat son yozing (0 — cheksiz).")
        return
    data = await state.get_data()
    await state.clear()
    add_sponsor(data["chat_id"], data.get("username"), data["title"], data["url"], int(text))
    await message.answer(
        f"✅ <b>{escape(data['title'])}</b> majburiy obunaga qo'shildi. "
        "Endi botdan foydalanmoqchi bo'lganlar bu kanalga ham obuna bo'lishi kerak.\n\n" + sponsors_text(),
        parse_mode="HTML", reply_markup=sponsors_keyboard()
    )


@dp.callback_query(F.data.startswith("sp_del:"))
async def sponsor_delete_ask(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    sponsor_id = int(callback.data.split(":")[1])
    sp = get_sponsor(sponsor_id)
    if not sp or not sp["active"]:
        await callback.answer("ℹ️ Bu homiy allaqachon olib tashlangan.", show_alert=True)
        return
    st = get_sponsor_stats(sponsor_id)
    await callback.answer()
    await callback.message.edit_text(
        f"🗑 <b>{escape(sp['title'])}</b> majburiy obunadan olib tashlansinmi?\n\n"
        f"Hozirgi natija: <b>{st['joined']}</b> ta obuna (statistika saqlanadi).",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Ha, olib tashlash", callback_data=f"sp_del_ok:{sponsor_id}")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="sp_refresh")],
        ])
    )


@dp.callback_query(F.data.startswith("sp_del_ok:"))
async def sponsor_delete_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    sponsor_id = int(callback.data.split(":")[1])
    deactivate_sponsor(sponsor_id)
    try:
        await callback.message.edit_text(sponsors_text(), parse_mode="HTML", reply_markup=sponsors_keyboard())
    except Exception:
        pass
    await callback.answer("🗑 Olib tashlandi")


# ============ ADMIN: E'LON (KINO REKLAMA) KANALLARI ============
def announce_channels_text() -> str:
    channels = list_announce_channels()
    if not channels:
        return (
            "📡 <b>E'lon (kino reklama) kanallari</b>\n\n"
            "Hozircha birorta ham kanal qo'shilmagan.\n"
            "«➕ Kanal qo'shish» tugmasi orqali xohlagancha kanal qo'shishingiz mumkin — "
            "kino yoki serial yuklaganingizda e'lon <b>barcha qo'shilgan kanallarga</b> avtomatik yuboriladi.\n\n"
            "ℹ️ Bot har bir kanalda <b>admin</b> (post yuborish huquqi bilan) bo'lishi shart."
        )
    lines = []
    for i, ch in enumerate(channels, start=1):
        uname = f" (@{ch['username']})" if ch.get("username") else f" (ID: <code>{ch['chat_id']}</code>)"
        lines.append(f"{i}. <b>{escape(ch['title'])}</b>{uname}")
    return (
        "📡 <b>E'lon (kino reklama) kanallari</b>\n\n"
        f"Jami faol kanallar: <b>{len(channels)}</b> ta\n\n"
        + "\n".join(lines)
        + "\n\nℹ️ Kino/serial e'lon qilinganda post <b>barcha shu kanallarga</b> yuboriladi."
    )


def announce_channels_keyboard() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="➕ Kanal qo'shish", callback_data="ann_add")]]
    for ch in list_announce_channels():
        rows.append([InlineKeyboardButton(
            text=f"🗑 O'chirish: {ch['title']}"[:58],
            callback_data=f"ann_del:{ch['id']}",
        )])
    rows.append([InlineKeyboardButton(text="🔄 Yangilash", callback_data="ann_refresh")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == BTN_ANNOUNCE_CHANNELS, F.chat.type == "private", default_state)
async def announce_channels_open(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        announce_channels_text(),
        parse_mode="HTML",
        reply_markup=announce_channels_keyboard(),
    )


@dp.callback_query(F.data == "ann_refresh")
async def announce_channels_refresh(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    try:
        await callback.message.edit_text(
            announce_channels_text(),
            parse_mode="HTML",
            reply_markup=announce_channels_keyboard(),
        )
    except Exception:
        pass
    await callback.answer("🔄 Yangilandi")


@dp.callback_query(F.data == "ann_add")
async def announce_channel_add_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.answer()
    await callback.message.answer(
        "➕ <b>E'lon kanali qo'shish</b>\n\n"
        "Avval botni kanalga <b>admin</b> qiling (xabar yuborish huquqi bilan). "
        "So'ngra quyidagilardan birini yuboring:\n"
        "• <code>@kanal_nomi</code> yoki <code>https://t.me/kanal_nomi</code>\n"
        "• kanal ID si (masalan: <code>-1001234567890</code>)\n"
        "• yoki o'sha kanaldan birorta xabarni shu yerga <b>forward</b> qiling (yopiq kanallar uchun)\n\n"
        "Bekor qilish: /restart",
        parse_mode="HTML",
    )
    await state.set_state(AnnounceChannelAdd.waiting_chat)


@dp.message(AnnounceChannelAdd.waiting_chat)
async def announce_channel_add_chat(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    ref = None
    origin = getattr(message, "forward_origin", None)
    fchat = getattr(origin, "chat", None) if origin else None
    if fchat is None:
        fchat = getattr(message, "forward_from_chat", None)
    if fchat is not None:
        ref = fchat.id
    elif text:
        m = re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{4,})/?$", text)
        if m:
            ref = "@" + m.group(1)
        elif re.fullmatch(r"-?\d{6,}", text):
            ref = int(text)
        elif re.fullmatch(r"@?[A-Za-z0-9_]{4,}", text):
            ref = "@" + text.lstrip("@")
    if ref is None:
        await message.answer(
            "⚠️ Tushunmadim. @nom, https://t.me/nom, ID yoki forward qilingan xabar yuboring "
            "(yopiq kanal bo'lsa — undan xabar forward qiling). Yoki /restart."
        )
        return
    try:
        chat = await bot.get_chat(ref)
    except Exception:
        await message.answer("❌ Kanal topilmadi. Bot u yerda admin ekanini tekshiring va qayta yuboring (yoki /restart).")
        return
    try:
        me = await bot.get_me()
        bm = await bot.get_chat_member(chat.id, me.id)
        bot_is_admin = bm.status in ("administrator", "creator")
    except Exception:
        bot_is_admin = False
    if not bot_is_admin:
        await message.answer(
            f"⚠️ Bot <b>{escape(chat.title or str(chat.id))}</b> da admin emas. "
            "Botni admin qilib, qayta yuboring (yoki /restart).",
            parse_mode="HTML",
        )
        return
    url = f"https://t.me/{chat.username}" if chat.username else getattr(chat, "invite_link", None)
    await state.clear()
    add_announce_channel(chat.id, chat.username, chat.title or str(chat.id), url=url)
    await message.answer(
        f"✅ <b>{escape(chat.title or str(chat.id))}</b> e'lon kanallariga qo'shildi!\n\n"
        + announce_channels_text(),
        parse_mode="HTML",
        reply_markup=announce_channels_keyboard(),
    )


@dp.callback_query(F.data.startswith("ann_del:"))
async def announce_channel_del_ask(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    cid = int(callback.data.split(":", 1)[1])
    ch = get_announce_channel(cid)
    if not ch:
        await callback.answer("ℹ️ Bu kanal allaqachon o'chirilgan.", show_alert=True)
        return
    await callback.answer()
    await callback.message.edit_text(
        f"🗑 <b>{escape(ch['title'])}</b> e'lon kanallaridan olib tashlansinmi?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Ha, o'chirish", callback_data=f"ann_del_ok:{cid}")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="ann_refresh")],
        ]),
    )


@dp.callback_query(F.data.startswith("ann_del_ok:"))
async def announce_channel_del_confirm(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    cid = int(callback.data.split(":", 1)[1])
    delete_announce_channel(cid)
    try:
        await callback.message.edit_text(
            announce_channels_text(),
            parse_mode="HTML",
            reply_markup=announce_channels_keyboard(),
        )
    except Exception:
        pass
    await callback.answer("🗑 O'chirildi")


@dp.message(Command("terms"), F.chat.type == "private")
async def terms_command(message: Message):
    await message.answer(terms_text(), parse_mode="HTML")


@dp.message(Command("paysupport"), F.chat.type == "private")
async def paysupport_command(message: Message):
    await message.answer(
        f"{PAYSUPPORT_MARKER}\n\n"
        "Muammoingizni shu xabarga javob (reply) qilib yozing: to'lov vaqti, summasi va nima bo'lganini "
        "bayon qiling. Admin ko'rib chiqadi.",
        reply_markup=ForceReply(input_field_placeholder="Muammoni yozing...")
    )


def is_paysupport_reply(message: Message) -> bool:
    replied = message.reply_to_message
    return bool(replied and replied.text and replied.text.startswith(PAYSUPPORT_MARKER))


@dp.message(is_paysupport_reply, F.chat.type == "private")
async def paysupport_message(message: Message):
    user = message.from_user
    text = message.text or message.caption or "(matnsiz xabar)"
    report = (
        "🆘 To'lov murojaati\n\n"
        f"👤 {user.full_name} (@{user.username or '—'})\n🆔 {user.id}\n\n{text}"
    )
    delivered = 0
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, report)
            delivered += 1
        except Exception:
            pass
    if delivered:
        await message.answer("✅ Murojaatingiz adminga yuborildi. Tez orada javob beriladi.")
    else:
        await message.answer("⚠️ Hozir adminga yetkazib bo'lmadi. Keyinroq qayta urinib ko'ring.")


@dp.message(F.text == BTN_ORDER, F.chat.type == "private", default_state)
async def order_button(message: Message):
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    await message.answer(
        "🎬 Kino/serial buyurtma berish uchun kanalga o'ting:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ O'tish", url=f"https://t.me/{CHANNEL_2.lstrip('@')}")]
        ])
    )


@dp.message(F.text == BTN_ALL_MOVIES, F.chat.type == "private", default_state)
async def all_movies_button(message: Message):
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    ann = list_announce_channels()
    url = None
    if ann:
        first = ann[0]
        url = first.get("url") or (f"https://t.me/{first['username']}" if first.get("username") else None)
    if not url and CHANNEL_1:
        url = f"https://t.me/{CHANNEL_1.lstrip('@')}"
    if not url:
        await message.answer("📂 Hozircha kanal ulanmagan.")
        return
    await message.answer(
        "📂 Barcha kino va seriallarni kanalimizdan kuzatib boring:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ Kanalga o'tish", url=url)]
        ])
    )


# ============ SHAXSIY CHAT: kod orqali kino/serial ============
@dp.message(F.text.regexp(r"^\d+$"), F.chat.type == "private", default_state)
async def get_content_by_code_private(message: Message):
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    await deliver_content_private(message.chat.id, message.text.strip(), message.from_user.id)


# ============ GURUH: kod yozilsa - kartochka chiqadi; obuna, reklama va uzatish cheklovi YO'Q ============
@dp.message(F.text.regexp(r"^\d+$"), F.chat.type.in_({"group", "supergroup"}))
async def get_content_by_code_group(message: Message):
    if message.chat.id not in GROUP_KB_CLEARED:
        await _clear_group_reply_keyboard(message)
    code = message.text.strip()
    movie = get_movie(code)
    series = get_series(code)
    if not movie and not series:
        return
    item = movie or series
    poster = item["poster_file_id"]
    info = append_movie_footer(premium_label(item) + item["info"], code, BOT_USERNAME, max_len=1024)
    deep_link = f"https://t.me/{BOT_USERNAME}?start={code}"
    kb_rows = [
        [InlineKeyboardButton(text="🎬 Botda tomosha qilish", url=deep_link)],
        [InlineKeyboardButton(text="📤 Ulashish", switch_inline_query=f"share_{code}")],
    ]
    if _has_any_trailer(item):
        if item.get("trailer_video_file_id"):
            kb_rows.insert(1, [InlineKeyboardButton(
                text="🎞 Qisqa video (treyler)",
                url=f"https://t.me/{BOT_USERNAME}?start=tr_{code}",
            )])
        elif item.get("trailer_url"):
            kb_rows.insert(1, [InlineKeyboardButton(
                text="▶️ Treyler (YouTube)",
                url=item["trailer_url"],
            )])
    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)
    # Guruhda kartochka himoyasiz: hamma uzata (forward) oladi va ulasha oladi; panel tugmalari ko'rinmaydi
    if poster:
        await message.answer_photo(photo=poster, caption=info, parse_mode="HTML", reply_markup=kb,
                                   protect_content=False)
    else:
        await message.answer(info, parse_mode="HTML", reply_markup=kb, protect_content=False)


async def send_trailer_for_item(chat_id: int, kind: str, code: str):
    """Kino yoki serialning qisqa videosi (yoki TMDB treyler havolasi)ni yuboradi."""
    item = get_movie(code) if kind == "movie" else get_series(code)
    if not item:
        await bot.send_message(chat_id, "❌ Bunday kodli kino yoki serial topilmadi.")
        return
    title = escape(item.get("title") or f"Kod #{code}")
    watch_label = "🎬 To'liq kinoni ko'rish" if kind == "movie" else "📺 Serialni ochish"
    rows = [[InlineKeyboardButton(text=watch_label, callback_data=f"pick:{code}")]]
    t_url = (item.get("trailer_url") or "").strip()
    if t_url.startswith(("https://", "http://")):
        lbl = "▶️ YouTube treyler" if "youtu" in t_url.lower() else "▶️ Treyler havola"
        rows.append([InlineKeyboardButton(text=lbl, url=t_url)])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)

    trailer_vid = item.get("trailer_video_file_id")
    if trailer_vid:
        caption = f"🎞 <b>{title}</b> — qisqa video (treyler)\n🔢 Kod: <code>{escape(code)}</code>"
        try:
            await bot.send_video(
                chat_id=chat_id,
                video=trailer_vid,
                caption=caption,
                parse_mode="HTML",
                reply_markup=kb,
                protect_content=False,
            )
            return
        except Exception as e:
            print(f"Treyler yuborishda xato: {e}")

    if t_url.startswith(("https://", "http://")):
        await bot.send_message(
            chat_id,
            f"▶️ <b>{title}</b> — treyler:\n{escape(t_url)}",
            parse_mode="HTML",
            reply_markup=kb,
        )
        return
    await bot.send_message(chat_id, "🚫 Bu kontent uchun qisqa video (treyler) hozircha mavjud emas.")


async def send_trailer_by_code(chat_id: int, code: str):
    movie = get_movie(code)
    if movie:
        await send_trailer_for_item(chat_id, "movie", code)
        return
    series = get_series(code)
    if series:
        await send_trailer_for_item(chat_id, "series", code)
        return
    await bot.send_message(chat_id, "❌ Bunday kodli kino yoki serial topilmadi.")


@dp.callback_query(F.data.startswith("trailer:"))
async def trailer_callback(callback: CallbackQuery):
    parts = callback.data.split(":", 2)
    if len(parts) != 3:
        await callback.answer()
        return
    _, kind, code = parts
    item = get_movie(code) if kind == "movie" else get_series(code)
    if not item or not _has_any_trailer(item):
        await callback.answer("🚫 Qisqa video (treyler) mavjud emas.", show_alert=True)
        return
    await callback.answer("🎞 Qisqa video yuborilmoqda...")
    await send_trailer_for_item(callback.message.chat.id, kind, code)


@dp.callback_query(F.data == "hd_none")
async def hd_none(callback: CallbackQuery):
    await callback.answer("🚫 Bu kinoning 1080p versiyasi hozircha mavjud emas.", show_alert=True)


@dp.callback_query(F.data.startswith("hd:"))
async def send_hd(callback: CallbackQuery):
    user_id = callback.from_user.id
    code = callback.data.split(":", 1)[1]
    movie = get_movie(code)
    if not movie or not movie.get("hd_video_file_id"):
        await callback.answer("🚫 Bu kinoning 1080p versiyasi mavjud emas.", show_alert=True)
        return
    if not can_access(user_id, movie["premium_level"]):
        await callback.answer()
        await send_premium_offer(callback.message.chat.id, user_id, locked=True,
                                 need_level=movie["premium_level"], item=movie, kind="movie")
        return
    if not is_admin(user_id) and get_premium_tier(user_id) < 1:
        await callback.answer()
        await send_premium_offer(
            callback.message.chat.id, user_id,
            locked=True, item=movie, kind="movie",
            note="🎞 <b>1080p Full HD sifatda ko'rish va uzatish Premium obunachilar uchun!</b>\n\n"
        )
        return
    await callback.answer("📥 1080p yuborilmoqda...")
    try:
        await bot.send_video(
            chat_id=callback.message.chat.id,
            video=movie["hd_video_file_id"],
            caption=format_storage_caption(movie["info"], code, BOT_USERNAME, quality="1080p Full HD", max_len=1024),
            parse_mode="HTML",
            protect_content=not can_forward(user_id, movie["premium_level"])
        )
    except Exception as e:
        print(f"1080p yuborishda xato: {e}")
        await callback.message.answer("⚠️ 1080p versiyani yuborib bo'lmadi. Keyinroq qayta urinib ko'ring.")


async def _check_series_access(callback: CallbackQuery, code: str):
    """Serial qismlariga ruxsatni tekshiradi. Ruxsat bo'lsa series dict, aks holda None qaytaradi."""
    if not await check_subscription(callback.from_user.id):
        await callback.answer("🔔 Avval /start bosib, kanallar va reklamadan o'ting.", show_alert=True)
        return None
    series = get_series(code)
    if not series:
        await callback.answer("❌ Serial topilmadi.", show_alert=True)
        return None
    if not can_access(callback.from_user.id, series["premium_level"]):
        await callback.answer()
        await send_premium_offer(
            callback.message.chat.id, callback.from_user.id,
            locked=True, need_level=series["premium_level"], item=series, kind="series",
        )
        return None
    return series


@dp.callback_query(F.data == "noop")
async def noop_callback(callback: CallbackQuery):
    await callback.answer()


@dp.callback_query(F.data.startswith("fav:"))
async def toggle_favorite_callback(callback: CallbackQuery):
    _, kind, code = callback.data.split(":", 2)
    user_id = callback.from_user.id
    if kind == "movie":
        item = get_movie(code)
    else:
        item = get_series(code)
    if not item:
        await callback.answer("❌ Kontent topilmadi.", show_alert=True)
        return
    added = toggle_favorite(user_id, kind, code)
    # Qayta chizish: yangi holatdagi tugmani qo'yamiz
    kb = (
        movie_keyboard(item, user_id=user_id, bot_username=BOT_USERNAME)
        if kind == "movie"
        else seasons_keyboard(code, item["seasons_count"], user_id=user_id,
                              bot_username=BOT_USERNAME, title=item.get("title", ""), series=item)
    )
    try:
        await callback.message.edit_reply_markup(reply_markup=kb)
    except Exception:
        pass
    await callback.answer("❤️ Sevimlilarga qo'shildi" if added else "💔 Sevimlilardan olib tashlandi")


@dp.callback_query(F.data.startswith("season:"))
async def send_season_episodes(callback: CallbackQuery):
    _, code, season = callback.data.split(":")
    season = int(season)
    series = await _check_series_access(callback, code)
    if not series:
        return
    episodes = get_episodes(code, season)
    if not episodes:
        await callback.answer("❌ Bu mavsumda hali qismlar yo'q.", show_alert=True)
        return
    await callback.message.edit_reply_markup(reply_markup=episodes_keyboard(code, season, episodes, page=0))
    await callback.answer(f"📺 {season}-mavsum ({len(episodes)} ta qism)")


@dp.callback_query(F.data.startswith("spage:"))
async def season_episodes_page(callback: CallbackQuery):
    _, code, season, page = callback.data.split(":")
    season, page = int(season), int(page)
    series = await _check_series_access(callback, code)
    if not series:
        return
    episodes = get_episodes(code, season)
    if not episodes:
        await callback.answer("❌ Qismlar topilmadi.", show_alert=True)
        return
    try:
        await callback.message.edit_reply_markup(reply_markup=episodes_keyboard(code, season, episodes, page=page))
    except Exception:
        pass
    await callback.answer()


@dp.callback_query(F.data.startswith("sback:"))
async def season_back_callback(callback: CallbackQuery):
    code = callback.data.split(":", 1)[1]
    series = get_series(code)
    if not series:
        await callback.answer("❌ Serial topilmadi.", show_alert=True)
        return
    try:
        await callback.message.edit_reply_markup(
            reply_markup=seasons_keyboard(
                code, series["seasons_count"], user_id=callback.from_user.id,
                bot_username=BOT_USERNAME, title=series.get("title", ""), series=series,
            )
        )
    except Exception:
        pass
    await callback.answer()


@dp.callback_query(F.data.startswith("ep:"))
async def send_single_episode(callback: CallbackQuery):
    _, code, season, ep_num = callback.data.split(":")
    season, ep_num = int(season), int(ep_num)
    series = await _check_series_access(callback, code)
    if not series:
        return
    ep = get_episode(code, season, ep_num)
    if not ep:
        await callback.answer("❌ Bu qism topilmadi.", show_alert=True)
        return
    await callback.answer(f"📥 {season}-mavsum, {ep_num}-qism yuborilmoqda...")
    uid = callback.from_user.id
    protect = not can_forward(uid, series["premium_level"])
    record_watch(uid, "series", code, season, ep_num)
    await callback.message.answer_video(
        video=ep["video_file_id"],
        caption=f"📺 {season}-mavsum | 🎬 {ep['episode_number']}-qism",
        protect_content=protect,
        reply_markup=episode_player_keyboard(code, season, ep_num, user_id=uid),
    )


@dp.callback_query(F.data.startswith("ep_all:"))
async def send_all_season_episodes(callback: CallbackQuery):
    _, code, season = callback.data.split(":")
    season = int(season)
    series = await _check_series_access(callback, code)
    if not series:
        return
    episodes = get_episodes(code, season)
    if not episodes:
        await callback.answer("❌ Bu mavsumda hali qismlar yo'q.", show_alert=True)
        return
    await callback.answer(f"📥 {len(episodes)} ta qism yuborilmoqda...")
    await callback.message.answer(f"📺 <b>{season}-mavsum</b> — {len(episodes)} ta qism:", parse_mode="HTML")
    uid = callback.from_user.id
    protect = not can_forward(uid, series["premium_level"])
    for ep in episodes:
        while True:
            try:
                await callback.message.answer_video(
                    video=ep["video_file_id"],
                    caption=f"📺 {season}-mavsum | 🎬 {ep['episode_number']}-qism",
                    protect_content=protect
                )
                break
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 0.5)
        await asyncio.sleep(0.35)
    record_watch(uid, "series", code, season, episodes[-1]["episode_number"])


# ============ /admin , /restart ============
@dp.message(Command("admin"), F.chat.type == "private")
async def admin_panel(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Sizda admin huquqi yo'q.")
        return
    await message.answer("👑 <b>Admin panel</b>", reply_markup=admin_reply_panel(), parse_mode="HTML")


@dp.message(Command("restart"), F.chat.type == "private")
async def restart_command(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    PENDING_EPISODES.pop(message.from_user.id, None)
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("ℹ️ Hozir hech qanday jarayon ketayotgani yo'q.")
        return
    await state.clear()
    await message.answer("🔄 Joriy jarayon bekor qilindi.")


# ============ ADMIN: KINO QO'SHISH ============
@dp.message(F.text == BTN_ADD_MOVIE, F.chat.type == "private", default_state)
async def add_movie_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🎬 <b>KINO QO'SHISH</b>\n\n🔢 Kino kodini kiriting:", parse_mode="HTML")
    await state.set_state(AddMovie.waiting_code)


@dp.message(AddMovie.waiting_code)
async def add_movie_code(message: Message, state: FSMContext):
    code = message.text.strip()
    if code_exists(code):
        await message.answer(f"⚠️ Bu kod ({code}) band. Boshqa kod kiriting:")
        return
    await state.update_data(code=code)
    await message.answer("🎥 Kino videosini yuboring:")
    await state.set_state(AddMovie.waiting_video)


@dp.message(AddMovie.waiting_video, F.video)
async def add_movie_video(message: Message, state: FSMContext):
    try:
        sent = await bot.send_video(chat_id=MOVIE_STORAGE_CHANNEL_ID, video=message.video.file_id)
        storage_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
        return
    await state.update_data(video_file_id=storage_file_id, video_storage_msg_id=sent.message_id,
                            hd_video_file_id=None, hd_storage_msg_id=None,
                            auto_poster_id=video_cover_id(message.video))
    await message.answer(
        "🎞 Bu kinoning <b>1080p</b> versiyasi bormi?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Ha, bor", callback_data="hd_yes"),
            InlineKeyboardButton(text="❌ Yo'q", callback_data="hd_no"),
        ]])
    )
    await state.set_state(AddMovie.waiting_hd_choice)


@dp.message(AddMovie.waiting_video)
async def add_movie_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.callback_query(F.data == "hd_yes", AddMovie.waiting_hd_choice)
async def add_movie_hd_yes(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.edit_text("🎞 1080p versiyani yuboring:")
    await state.set_state(AddMovie.waiting_hd)
    await callback.answer()


@dp.callback_query(F.data == "hd_no", AddMovie.waiting_hd_choice)
async def add_movie_hd_no(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.edit_text("❌ 1080p versiya yo'q.")
    await ask_movie_poster(callback.message.chat.id, state)
    await callback.answer()


@dp.message(AddMovie.waiting_hd_choice)
async def add_movie_hd_choice_wrong(message: Message):
    await message.answer("⚠️ Iltimos, yuqoridagi tugmalardan birini bosing (yoki /restart).")


@dp.message(AddMovie.waiting_hd, F.video)
async def add_movie_hd(message: Message, state: FSMContext):
    try:
        sent = await bot.send_video(chat_id=MOVIE_STORAGE_CHANNEL_ID, video=message.video.file_id)
        hd_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
        return
    await state.update_data(hd_video_file_id=hd_file_id, hd_storage_msg_id=sent.message_id)
    await message.answer("✅ 1080p versiya qabul qilindi.")
    await ask_movie_poster(message.chat.id, state)


@dp.message(AddMovie.waiting_hd)
async def add_movie_hd_wrong(message: Message):
    await message.answer("⚠️ Iltimos, 1080p video fayl yuboring (yoki /restart).")


def video_cover_id(video):
    """Video ustidagi rasm (muqova yoki kichik nusxa) file_id si; yo'q bo'lsa None."""
    cover = getattr(video, "cover", None)
    if cover:
        return cover[-1].file_id
    thumb = getattr(video, "thumbnail", None) or getattr(video, "thumb", None)
    return thumb.file_id if thumb else None


MOVIE_INFO_PROMPT = (
    "📝 Endi kino haqida ma'lumot kiriting.\n\n"
    "Masalan:\n🎬 Nomi\n📅 Yili\n🌐 Tili\n🎭 Janri\n⭐ Reytingi"
)


TRAILER_PROMPT_TEXT = (
    "🎞 <b>Qisqa video (treyler / tizer)</b>\n\n"
    "Bu kinoning qisqa videosini yuborishingiz mumkin — u foydalanuvchilar uchun "
    "«🎞 Qisqa video» tugmasi ostida va kanal e'lonida avtomatik ishlatiladi.\n\n"
    "• Qisqa videoni yuboring\n"
    "• Yoki treyler havolasini (YouTube/HTTP) yozing\n"
    "• Kerak bo'lmasa — «⏭ O'tkazib yuborish» ni bosing"
)


async def ask_trailer_step(chat_id: int, state: FSMContext, kind: str = "movie"):
    data = await state.get_data()
    t_url = (data.get("trailer_url") or (data.get("tmdb_meta") or {}).get("trailer_url") or "").strip()
    extra = f"\n\n✅ TMDB treyler topildi: <code>{escape(t_url)}</code>" if t_url else ""
    label = "serial" if kind == "series" else "kino"
    text = TRAILER_PROMPT_TEXT.replace("kinoning", f"{label}ning") + extra
    rows = []
    if t_url.startswith(("https://", "http://")):
        rows.append([InlineKeyboardButton(text="▶️ TMDB treylerni ko'rish", url=t_url)])
    rows.append([InlineKeyboardButton(text="⏭ O'tkazib yuborish", callback_data=f"trailer_skip:{kind}")])
    await state.set_state(AddSeries.waiting_trailer if kind == "series" else AddMovie.waiting_trailer)
    await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


async def ask_movie_poster(chat_id: int, state: FSMContext):
    """Poster + ma'lumot bosqichi: TMDB ulangan bo'lsa, darhol TMDB nomi/ID so'raladi."""
    data = await state.get_data()
    auto = data.get("auto_poster_id")
    if TMDB_API_KEY:
        await state.update_data(tmdb_kind="movie", tmdb_mode="add", tmdb_candidates=[])
        await state.set_state(TmdbLookup.waiting_query)
        rows = []
        if auto:
            rows.append([InlineKeyboardButton(text="✅ Video ustidagi rasmni olish", callback_data="poster_auto")])
        rows.append([InlineKeyboardButton(text="📷 Qo'lda rasm yuborish", callback_data="tmdb_manual")])
        await bot.send_message(
            chat_id,
            "🤖 <b>TMDB Avto-to'ldirish</b>\n\n"
            "Kino <b>nomini</b> (masalan: <code>Interstellar</code> yoki <code>Avatar 2009</code>), "
            "<b>TMDB ID</b> sini yoki <b>havolasini</b> yozing — poster, barcha ma'lumotlar "
            "va treyler avtomatik olinadi!\n\n"
            "📷 Yoki to'g'ridan-to'g'ri poster rasmini yuboring.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
        return

    await state.set_state(AddMovie.waiting_poster)
    if auto:
        try:
            buf = io.BytesIO()
            await bot.download(auto, destination=buf)
            sent = await bot.send_photo(
                chat_id,
                BufferedInputFile(buf.getvalue(), filename="poster.jpg"),
                caption=(
                    "🖼 <b>Video ustidagi rasm</b> kinoning fon rasmi (poster) sifatida olindi.\n\n"
                    "✅ Shu rasm yaxshi bo'lsa, tugmani bosing.\n"
                    "📷 Telegram video rasmini kichik o'lchamda beradi. Sifatliroq poster kerak bo'lsa, "
                    "shu yerga rasm yuboring."
                ),
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="✅ Shu rasm yaxshi", callback_data="poster_auto")],
                    [InlineKeyboardButton(text="🤖 TMDB dan avto-to'ldirish", callback_data="tmdb_fill:movie")],
                ])
            )
            await state.update_data(auto_poster_photo_id=sent.photo[-1].file_id)
            return
        except Exception as e:
            print(f"Video rasmini poster qilib bo'lmadi: {e}")
    await bot.send_message(
        chat_id,
        "🖼 Endi kino posterini (fon rasmini) yuboring:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🤖 TMDB dan avto-to'ldirish", callback_data="tmdb_fill:movie")],
        ]),
    )


async def ask_series_poster(chat_id: int, state: FSMContext):
    """Serial uchun poster + ma'lumot bosqichi (TMDB ulangan bo'lsa darhol qidiruv)."""
    if TMDB_API_KEY:
        await state.update_data(tmdb_kind="series", tmdb_mode="add", tmdb_candidates=[])
        await state.set_state(TmdbLookup.waiting_query)
        await bot.send_message(
            chat_id,
            "✅ Barcha mavsumlar yuklandi!\n\n"
            "🤖 <b>TMDB Avto-to'ldirish</b>\n\n"
            "Serial <b>nomini</b> (masalan: <code>Dark</code> yoki <code>Breaking Bad</code>), "
            "<b>TMDB ID</b> sini yoki <b>havolasini</b> yozing — poster, barcha ma'lumotlar "
            "va treyler avtomatik olinadi!\n\n"
            "📷 Yoki to'g'ridan-to'g'ri poster rasmini yuboring.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📷 Qo'lda rasm yuborish", callback_data="tmdb_manual")],
            ]),
        )
        return
    await bot.send_message(
        chat_id,
        "✅ Barcha mavsumlar yuklandi!\n\n🖼 Endi serial posterini (fon rasmini) yuboring:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🤖 TMDB dan avto-to'ldirish", callback_data="tmdb_fill:series")],
        ]),
    )
    await state.set_state(AddSeries.waiting_poster)


@dp.callback_query(F.data == "poster_auto", StateFilter(AddMovie.waiting_poster, TmdbLookup.waiting_query))
async def add_movie_poster_auto(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    photo_id = data.get("auto_poster_photo_id")
    if not photo_id and data.get("auto_poster_id"):
        try:
            buf = io.BytesIO()
            await bot.download(data["auto_poster_id"], destination=buf)
            sent = await bot.send_photo(
                callback.message.chat.id,
                BufferedInputFile(buf.getvalue(), filename="poster.jpg"),
                caption="✅ Video ustidagi rasm poster sifatida tanlandi.",
            )
            photo_id = sent.photo[-1].file_id
        except Exception as e:
            print(f"Video rasmini yuklab bo'lmadi: {e}")
    if not photo_id:
        await callback.answer("❌ Poster topilmadi. Rasm yuboring.", show_alert=True)
        return
    await state.update_data(poster_file_id=photo_id)
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.message.answer(MOVIE_INFO_PROMPT)
    await state.set_state(AddMovie.waiting_info)
    await callback.answer("✅ Poster tanlandi")


@dp.message(AddMovie.waiting_poster, F.photo)
async def add_movie_poster(message: Message, state: FSMContext):
    await state.update_data(poster_file_id=message.photo[-1].file_id)
    await message.answer(
        "📝 Endi kino haqida ma'lumot kiriting.\n\n"
        "Masalan:\n🎬 Nomi\n📅 Yili\n🌐 Tili\n🎭 Janri\n⭐ Reytingi"
    )
    await state.set_state(AddMovie.waiting_info)


@dp.message(AddMovie.waiting_poster)
async def add_movie_poster_wrong(message: Message):
    await message.answer("⚠️ Iltimos, rasm (poster) yuboring.")


@dp.message(AddMovie.waiting_info)
async def add_movie_info(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("⚠️ Iltimos, kino haqida matn yuboring.")
        return
    await state.update_data(info=message.text)
    await ask_trailer_step(message.chat.id, state, kind="movie")


@dp.message(AddMovie.waiting_trailer, F.video)
async def add_movie_trailer_video(message: Message, state: FSMContext):
    try:
        sent = await bot.send_video(chat_id=MOVIE_STORAGE_CHANNEL_ID, video=message.video.file_id)
        trailer_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Qisqa videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
        return
    await state.update_data(trailer_video_file_id=trailer_file_id)
    await message.answer(
        "✅ Qisqa video (treyler) qabul qilindi!\n\n💎 Bu kino qaysi turda bo'lsin?",
        reply_markup=content_level_keyboard("movie_lvl")
    )
    await state.set_state(AddMovie.waiting_premium)


@dp.message(AddMovie.waiting_trailer)
async def add_movie_trailer_text(message: Message, state: FSMContext):
    url = validate_trailer_url(message.text or "")
    if not url:
        await message.answer(
            "⚠️ Iltimos, qisqa video fayl yuboring, http/https treyler havolasini yozing "
            "yoki «⏭ O'tkazib yuborish» tugmasini bosing."
        )
        return
    await state.update_data(trailer_url=url)
    await message.answer(
        "✅ Treyler havola saqlandi!\n\n💎 Bu kino qaysi turda bo'lsin?",
        reply_markup=content_level_keyboard("movie_lvl")
    )
    await state.set_state(AddMovie.waiting_premium)


@dp.callback_query(F.data == "trailer_skip:movie", AddMovie.waiting_trailer)
async def add_movie_trailer_skip(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(AddMovie.waiting_premium)
    await callback.message.edit_text(
        "💎 Bu kino qaysi turda bo'lsin?",
        reply_markup=content_level_keyboard("movie_lvl")
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("movie_lvl:"), AddMovie.waiting_premium)
async def add_movie_save(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    level = int(callback.data.split(":")[1])
    if level not in CONTENT_LEVEL_NAMES:
        return
    data = await state.get_data()
    t_vid = data.get("trailer_video_file_id")
    t_url = data.get("trailer_url") or (data.get("tmdb_meta") or {}).get("trailer_url")
    info_with_footer = append_movie_footer(data["info"], data["code"], BOT_USERNAME, max_len=950)
    hd_file_id = data.get("hd_video_file_id")
    if data.get("video_storage_msg_id"):
        try:
            await bot.edit_message_caption(
                chat_id=MOVIE_STORAGE_CHANNEL_ID,
                message_id=data["video_storage_msg_id"],
                caption=format_storage_caption(
                    info_with_footer, data["code"], BOT_USERNAME,
                    quality="720p" if hd_file_id else None, max_len=1024,
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass
    if hd_file_id and data.get("hd_storage_msg_id"):
        try:
            await bot.edit_message_caption(
                chat_id=MOVIE_STORAGE_CHANNEL_ID,
                message_id=data["hd_storage_msg_id"],
                caption=format_storage_caption(
                    info_with_footer, data["code"], BOT_USERNAME,
                    quality="1080p Full HD", max_len=1024,
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass
    add_movie(
        data["code"], data["poster_file_id"], data["video_file_id"], info_with_footer, level,
        hd_file_id, meta=data.get("tmdb_meta"),
        trailer_video_file_id=t_vid, trailer_url=t_url,
    )
    await state.clear()
    await callback.message.edit_text(
        f"✅ Kino muvaffaqiyatli saqlandi! ({CONTENT_LEVEL_NAMES[level]})\n\n🔢 Kod: <b>{data['code']}</b>",
        parse_mode="HTML"
    )
    await callback.message.answer(
        "📢 Kanalga qanday e'lon qilaylik?",
        reply_markup=announce_choice_keyboard("movie", data["code"], has_trailer=bool(t_vid))
    )
    await callback.answer()


@dp.message(AddMovie.waiting_premium)
async def add_movie_premium_wrong(message: Message):
    await message.answer("⚠️ Iltimos, yuqoridagi tugmalardan birini bosing (yoki /restart).")


# ============ ADMIN: TMDB AVTO-TO'LDIRISH ============
def _tmdb_candidates_keyboard(candidates: list[dict], mode: str = "add") -> InlineKeyboardMarkup:
    rows = []
    for c in candidates:
        yr = f" ({c['year']})" if c.get("year") else ""
        rt = f" ⭐{c['rating']}" if c.get("rating") else ""
        label = f"🎬 {c['title']}{yr}{rt}"[:60]
        rows.append([InlineKeyboardButton(text=label, callback_data=f"tmdb_pick:{c['id']}")])
    bottom = [InlineKeyboardButton(text="🔄 Boshqa nom", callback_data="tmdb_retry")]
    if mode == "edit":
        bottom.append(InlineKeyboardButton(text="❌ Bekor qilish", callback_data="tmdb_manual"))
    else:
        bottom.append(InlineKeyboardButton(text="✍️ Qo'lda", callback_data="tmdb_manual"))
    rows.append(bottom)
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _show_tmdb_preview(target_msg: Message, state: FSMContext, result: dict,
                             kind: str, mode: str = "add", has_list: bool = False,
                             poster_file_id_override: str | None = None):
    poster_bytes = None if poster_file_id_override else await download_poster(result.get("poster_url"))
    meta = extract_meta_dict(result)
    t_url = (result.get("trailer_url") or "").strip()

    apply_label = "✅ Shu ma'lumot bilan yangilash" if mode == "edit" else "✅ Hammasini ishlatish"
    rows = [[InlineKeyboardButton(text=apply_label, callback_data="tmdb_apply")]]
    rows.append([
        InlineKeyboardButton(text="✏️ Nomini tahrirlash", callback_data="tmdb_edit_title"),
        InlineKeyboardButton(text="📝 Tavsifni tahrirlash", callback_data="tmdb_edit_overview"),
    ])
    if mode == "add":
        rows.append([InlineKeyboardButton(text="🖼 Faqat posterni olish", callback_data="tmdb_poster_only")])
    if t_url.startswith(("https://", "http://")):
        rows.append([InlineKeyboardButton(text="▶️ Treyler (YouTube)", url=t_url)])
    nav_row = []
    if has_list:
        nav_row.append(InlineKeyboardButton(text="🔙 Ro'yxatga", callback_data="tmdb_back_list"))
    nav_row.append(InlineKeyboardButton(text="🔄 Boshqa nom", callback_data="tmdb_retry"))
    nav_row.append(InlineKeyboardButton(
        text="❌ Bekor" if mode == "edit" else "✍️ Qo'lda",
        callback_data="tmdb_manual",
    ))
    rows.append(nav_row)
    kb = InlineKeyboardMarkup(inline_keyboard=rows)

    caption = result["info"]
    notes = []
    tr_provider = result.get("translation_provider")
    if tr_provider == "gemini":
        notes.append("🇺🇿 <i>Gemini AI bilan tarjima qilindi</i>")
    elif tr_provider == "google":
        notes.append("🇺🇿 <i>Google Translate bilan tarjima qilindi</i>")
    elif tr_provider == "uz_native":
        notes.append("🇺🇿 <i>TMDB (o'zbekcha)</i>")
    if t_url:
        notes.append("🎞 <i>YouTube treyler topildi!</i>")
    if notes:
        note_block = "\n\n" + " • ".join(notes)
        if len(caption) + len(note_block) <= 1020:
            caption += note_block

    preview_poster_id = poster_file_id_override
    if poster_file_id_override:
        await target_msg.answer_photo(
            poster_file_id_override,
            caption=caption[:1024],
            parse_mode="HTML",
            reply_markup=kb,
        )
    elif poster_bytes:
        sent = await target_msg.answer_photo(
            BufferedInputFile(poster_bytes, filename="tmdb_poster.jpg"),
            caption=caption[:1024],
            parse_mode="HTML",
            reply_markup=kb,
        )
        preview_poster_id = sent.photo[-1].file_id
    else:
        await target_msg.answer(caption, parse_mode="HTML", reply_markup=kb)

    await state.update_data(
        tmdb_preview_poster_id=preview_poster_id,
        tmdb_preview_info=result["info"],
        tmdb_preview_meta=meta,
        tmdb_preview_overview=result.get("overview", ""),
        tmdb_preview_provider=tr_provider,
        tmdb_preview_has_list=has_list,
        tmdb_kind=kind,
    )
    await state.set_state(TmdbLookup.waiting_confirm)


@dp.callback_query(F.data == "tmdb_edit_title", TmdbLookup.waiting_confirm)
async def tmdb_edit_title_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(TmdbLookup.waiting_edit_title)
    await callback.answer()
    await callback.message.answer(
        "✏️ <b>Yangi kino/serial nomini yozing</b> (o'zbekcha):\n<i>Bekor qilish: /restart</i>",
        parse_mode="HTML",
    )


@dp.message(TmdbLookup.waiting_edit_title)
async def tmdb_edit_title_save(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    new_title = (message.text or "").strip()
    if new_title.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not new_title:
        await message.answer("⚠️ Iltimos, nomni matn ko'rinishida yuboring.")
        return
    data = await state.get_data()
    meta = dict(data.get("tmdb_preview_meta") or {})
    meta["title"] = new_title
    kind = data.get("tmdb_kind", "movie")
    overview = data.get("tmdb_preview_overview", "")
    info = build_tmdb_caption(
        title=new_title,
        year=meta.get("year"),
        genres=meta.get("genres"),
        country=meta.get("country"),
        language=meta.get("language"),
        rating_imdb=meta.get("rating_imdb"),
        duration_min=meta.get("duration_min"),
        director=meta.get("director"),
        cast_names=meta.get("cast_names"),
        overview=overview,
        kind=kind,
    )
    updated_result = {
        **meta,
        "overview": overview,
        "info": info,
        "translation_provider": data.get("tmdb_preview_provider"),
    }
    await _show_tmdb_preview(
        message, state, updated_result,
        kind=kind,
        mode=data.get("tmdb_mode", "add"),
        has_list=bool(data.get("tmdb_preview_has_list")),
        poster_file_id_override=data.get("tmdb_preview_poster_id"),
    )


@dp.callback_query(F.data == "tmdb_edit_overview", TmdbLookup.waiting_confirm)
async def tmdb_edit_overview_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(TmdbLookup.waiting_edit_overview)
    await callback.answer()
    await callback.message.answer(
        "📝 <b>Yangi tavsif matnini yozing</b> (o'zbekcha):\n<i>Bekor qilish: /restart</i>",
        parse_mode="HTML",
    )


@dp.message(TmdbLookup.waiting_edit_overview)
async def tmdb_edit_overview_save(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    new_overview = (message.text or "").strip()
    if new_overview.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not new_overview:
        await message.answer("⚠️ Iltimos, tavsifni matn ko'rinishida yuboring.")
        return
    data = await state.get_data()
    meta = dict(data.get("tmdb_preview_meta") or {})
    kind = data.get("tmdb_kind", "movie")
    info = build_tmdb_caption(
        title=meta.get("title") or "Nomsiz",
        year=meta.get("year"),
        genres=meta.get("genres"),
        country=meta.get("country"),
        language=meta.get("language"),
        rating_imdb=meta.get("rating_imdb"),
        duration_min=meta.get("duration_min"),
        director=meta.get("director"),
        cast_names=meta.get("cast_names"),
        overview=new_overview,
        kind=kind,
    )
    updated_result = {
        **meta,
        "overview": new_overview,
        "info": info,
        "translation_provider": data.get("tmdb_preview_provider"),
    }
    await _show_tmdb_preview(
        message, state, updated_result,
        kind=kind,
        mode=data.get("tmdb_mode", "add"),
        has_list=bool(data.get("tmdb_preview_has_list")),
        poster_file_id_override=data.get("tmdb_preview_poster_id"),
    )


@dp.callback_query(F.data.startswith("tmdb_fill:"), StateFilter(AddMovie.waiting_poster, AddSeries.waiting_poster))
async def tmdb_fill_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    if not TMDB_API_KEY:
        await callback.answer(
            "ℹ️ .env faylida TMDB_API_KEY o'rnatilmagan. Hozircha posterni qo'lda yuboring.",
            show_alert=True,
        )
        return
    kind = callback.data.split(":", 1)[1]
    await state.update_data(tmdb_kind=kind, tmdb_mode="add", tmdb_candidates=[])
    await state.set_state(TmdbLookup.waiting_query)
    await callback.answer()
    await callback.message.answer(
        "🤖 <b>TMDB Avto-to'ldirish</b>\n\n"
        "Kino/serial nomini (masalan: <code>Interstellar</code> yoki <code>Avatar 2009</code>), "
        "TMDB ID sini yoki havolasini yozing.\n"
        "Qo'lda davom etish uchun pastdagi tugmani bosing 👇",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✍️ Qo'lda kiritish", callback_data="tmdb_manual")],
        ]),
    )


@dp.callback_query(
    F.data == "tmdb_manual",
    StateFilter(TmdbLookup.waiting_query, TmdbLookup.waiting_pick, TmdbLookup.waiting_confirm),
)
async def tmdb_back_manual(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    if data.get("tmdb_mode") == "edit":
        await state.clear()
        await callback.answer()
        await callback.message.answer("🚫 TMDB yangilash bekor qilindi.")
        return
    kind = data.get("tmdb_kind", "movie")
    await state.set_state(AddSeries.waiting_poster if kind == "series" else AddMovie.waiting_poster)
    await callback.answer()
    await callback.message.answer("🖼 Posterni (fon rasmini) qo'lda yuboring:")


@dp.message(TmdbLookup.waiting_query, F.photo)
async def tmdb_query_photo_fallback(message: Message, state: FSMContext):
    """TMDB qidiruv bosqichida admin to'g'ridan-to'g'ri rasm yuborsa — qo'lda poster sifatida qabul qilinadi."""
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    if data.get("tmdb_mode") == "edit":
        await message.answer("⚠️ Iltimos, kino/serial nomini yoki TMDB ID sini yozing.")
        return
    kind = data.get("tmdb_kind", "movie")
    await state.update_data(poster_file_id=message.photo[-1].file_id)
    await state.set_state(AddSeries.waiting_info if kind == "series" else AddMovie.waiting_info)
    await message.answer(MOVIE_INFO_PROMPT)


@dp.message(TmdbLookup.waiting_query)
async def tmdb_query_receive(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    query = (message.text or "").strip()
    if query.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not query:
        await message.answer("⚠️ Kino nomini, TMDB ID sini yoki havolasini yozing.")
        return
    data = await state.get_data()
    kind = data.get("tmdb_kind", "movie")
    mode = data.get("tmdb_mode", "add")
    wait_msg = await message.answer("🔎 TMDB dan qidirilmoqda...")
    try:
        candidates = await search_tmdb_candidates(query, kind=kind, limit=6)
    except Exception as e:
        await wait_msg.edit_text(f"⚠️ TMDB so'rovida xato: {e}\nQayta nom yozing yoki «Qo'lda»ni bosing.")
        return
    if not candidates:
        await wait_msg.edit_text(
            "❌ TMDB da topilmadi. Boshqa nom (yoki inglizcha nomi + yili) bilan urinib ko'ring:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(
                    text="❌ Bekor qilish" if mode == "edit" else "✍️ Qo'lda kiritish",
                    callback_data="tmdb_manual",
                )],
            ]),
        )
        return

    if len(candidates) == 1 or candidates[0].get("direct"):
        first = candidates[0]
        eff_kind = first.get("kind", kind)
        result = first.get("details")
        if not result:
            try:
                result = await fetch_tmdb_details(first["id"], kind=eff_kind)
            except Exception as e:
                await wait_msg.edit_text(f"⚠️ TMDB tafsilotlarini olishda xato: {e}")
                return
        if not result:
            await wait_msg.edit_text("❌ Tafsilotlar topilmadi. Boshqa nom bilan urinib ko'ring.")
            return
        try:
            await wait_msg.delete()
        except Exception:
            pass
        await state.update_data(tmdb_candidates=[])
        await _show_tmdb_preview(message, state, result, kind=eff_kind, mode=mode, has_list=False)
        return

    await state.update_data(tmdb_candidates=candidates)
    await state.set_state(TmdbLookup.waiting_pick)
    used_q = (candidates[0].get("search_query") or "").strip()
    if used_q and used_q.casefold() != query.casefold():
        header = f"🔎 <b>«{escape(query)}»</b> → <i>«{escape(used_q)}»</i> bo'yicha {len(candidates)} ta natija topildi."
    else:
        header = f"🔎 <b>«{escape(query)}»</b> bo'yicha {len(candidates)} ta natija topildi."
    await wait_msg.edit_text(
        f"{header}\n\nKeraklisini tanlang:",
        parse_mode="HTML",
        reply_markup=_tmdb_candidates_keyboard(candidates, mode=mode),
    )


@dp.callback_query(F.data.startswith("tmdb_pick:"), TmdbLookup.waiting_pick)
async def tmdb_pick_callback(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    try:
        tmdb_id = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    data = await state.get_data()
    kind = data.get("tmdb_kind", "movie")
    mode = data.get("tmdb_mode", "add")
    candidates = data.get("tmdb_candidates") or []
    for c in candidates:
        if c.get("id") == tmdb_id and c.get("kind"):
            kind = c["kind"]
            break
    await callback.answer("📥 Ma'lumotlar yuklanmoqda...")
    wait_msg = await callback.message.answer("⏳ TMDB dan poster va ma'lumotlar yuklanmoqda...")
    try:
        result = await fetch_tmdb_details(tmdb_id, kind=kind)
    except Exception as e:
        await wait_msg.edit_text(f"⚠️ TMDB so'rovida xato: {e}")
        return
    if not result:
        await wait_msg.edit_text("❌ Ma'lumotlarni yuklab bo'lmadi.")
        return
    try:
        await wait_msg.delete()
    except Exception:
        pass
    await _show_tmdb_preview(callback.message, state, result, kind=kind, mode=mode, has_list=len(candidates) > 1)


@dp.callback_query(F.data == "tmdb_back_list", TmdbLookup.waiting_confirm)
async def tmdb_back_list_callback(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    candidates = data.get("tmdb_candidates") or []
    mode = data.get("tmdb_mode", "add")
    if not candidates:
        await state.set_state(TmdbLookup.waiting_query)
        await callback.answer()
        await callback.message.answer("🔎 Qayta qidirish uchun kino/serial nomini yozing:")
        return
    await state.set_state(TmdbLookup.waiting_pick)
    await callback.answer()
    await callback.message.answer(
        "🔎 Natijalardan keraklisini tanlang:",
        reply_markup=_tmdb_candidates_keyboard(candidates, mode=mode),
    )


@dp.callback_query(F.data == "tmdb_retry", StateFilter(TmdbLookup.waiting_pick, TmdbLookup.waiting_confirm))
async def tmdb_retry_callback(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(TmdbLookup.waiting_query)
    await callback.answer()
    await callback.message.answer("🔎 Qayta qidirish uchun kino/serial nomini yozing:")


@dp.callback_query(F.data == "tmdb_poster_only", TmdbLookup.waiting_confirm)
async def tmdb_poster_only_callback(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    poster_id = data.get("tmdb_preview_poster_id")
    if not poster_id:
        await callback.answer("❌ TMDB da poster topilmadi. Qo'lda rasm yuboring.", show_alert=True)
        return
    kind = data.get("tmdb_kind", "movie")
    meta = data.get("tmdb_preview_meta") or {}
    await state.update_data(
        poster_file_id=poster_id,
        tmdb_meta=meta,
        trailer_url=meta.get("trailer_url"),
    )
    await state.set_state(AddSeries.waiting_info if kind == "series" else AddMovie.waiting_info)
    await callback.answer("✅ Poster tanlandi")
    await callback.message.answer(MOVIE_INFO_PROMPT)


@dp.callback_query(F.data == "tmdb_apply", TmdbLookup.waiting_confirm)
async def tmdb_apply_callback(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    poster_id = data.get("tmdb_preview_poster_id")
    info = data.get("tmdb_preview_info")
    meta = data.get("tmdb_preview_meta") or {}
    kind = data.get("tmdb_kind", "movie")
    mode = data.get("tmdb_mode", "add")

    if mode == "edit":
        edit_kind = data.get("edit_kind", kind)
        edit_code = data.get("edit_code", "")
        info_with_footer = append_movie_footer(info, edit_code, BOT_USERNAME, max_len=950)
        ok = apply_tmdb_to_content(edit_kind, edit_code, info_with_footer, meta=meta, poster_file_id=poster_id)
        await state.clear()
        if ok:
            await callback.answer("✅ Yangilandi!")
            await callback.message.answer(
                f"✅ Kod <b>{escape(edit_code)}</b> TMDB ma'lumotlari bilan muvaffaqiyatli yangilandi!",
                parse_mode="HTML",
            )
        else:
            await callback.answer("❌ Kontent topilmadi.", show_alert=True)
        return

    if not poster_id:
        await state.update_data(info=info, tmdb_meta=meta, trailer_url=meta.get("trailer_url"))
        await state.set_state(AddSeries.waiting_poster if kind == "series" else AddMovie.waiting_poster)
        await callback.answer()
        await callback.message.answer("🖼 TMDB da poster yo'q ekan. Rasmni qo'lda yuboring:")
        return
    await state.update_data(
        poster_file_id=poster_id,
        info=info,
        tmdb_meta=meta,
        trailer_url=meta.get("trailer_url"),
    )
    await callback.answer("✅ Ma'lumot qo'llandi")
    await ask_trailer_step(callback.message.chat.id, state, kind=kind)


@dp.message(F.text == BTN_DEL_MOVIE, F.chat.type == "private", default_state)
async def delete_movie_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 O'chirmoqchi bo'lgan kino kodini kiriting:")
    await state.set_state(DeleteMovie.waiting_code)


@dp.message(DeleteMovie.waiting_code)
async def delete_movie_code(message: Message, state: FSMContext):
    code = message.text.strip()
    deleted = delete_movie(code)
    await state.clear()
    if deleted:
        await message.answer(f"🗑 Kod <b>{code}</b> bo'yicha kino o'chirildi.", parse_mode="HTML")
    else:
        await message.answer(f"❌ Kod <b>{code}</b> bo'yicha kino topilmadi.", parse_mode="HTML")


# ============ ADMIN: MAVJUD KINOGA 1080p QO'SHISH ============
@dp.message(F.text == BTN_ADD_HD, F.chat.type == "private", default_state)
async def add_hd_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    total = count_movies_without_hd()
    codes = get_movies_without_hd(60)
    if codes:
        more = f" ... va yana {total - len(codes)} ta" if total > len(codes) else ""
        text = f"🎞 1080p versiyasi yo'q kinolar ({total} ta):\n{', '.join(codes)}{more}\n\n"
    else:
        text = "✅ Barcha kinolarda 1080p versiya bor.\n\n"
    await message.answer(text + "🔢 1080p qo'shmoqchi bo'lgan kino kodini kiriting:")
    await state.set_state(AddHD.waiting_code)


@dp.message(AddHD.waiting_code)
async def add_hd_code(message: Message, state: FSMContext):
    code = message.text.strip()
    movie = get_movie(code)
    if not movie:
        await message.answer(f"❌ Bu kodli ({code}) kino topilmadi. Boshqa kod kiriting:")
        return
    await state.update_data(code=code)
    note = "ℹ️ Bu kinoda 1080p allaqachon bor, yangisi uni almashtiradi.\n\n" if movie.get("hd_video_file_id") else ""
    await message.answer(note + "🎞 1080p videoni yuboring:")
    await state.set_state(AddHD.waiting_video)


@dp.message(AddHD.waiting_video, F.video)
async def add_hd_video(message: Message, state: FSMContext):
    data = await state.get_data()
    movie = get_movie(data["code"])
    hd_caption = (
        format_storage_caption(
            movie["info"], data["code"], BOT_USERNAME,
            quality="1080p Full HD", max_len=1024,
        )
        if movie else None
    )
    try:
        sent = await bot.send_video(
            chat_id=MOVIE_STORAGE_CHANNEL_ID,
            video=message.video.file_id,
            caption=hd_caption,
            parse_mode="HTML" if hd_caption else None,
        )
        hd_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
        return
    set_movie_hd(data["code"], hd_file_id)
    await state.clear()
    await message.answer(f"✅ {data['code']}-kodli kinoga 1080p versiya saqlandi. Premium obunachilar uni 1080p da ko'ra oladi.")


@dp.message(AddHD.waiting_video)
async def add_hd_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


# ============ QISMLARNI YIG'ISH VA SAQLASH (umumiy yordamchilar) ============
def finish_keyboard(callback_data: str, text: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=text, callback_data=callback_data)]
    ])


def buffer_video(user_id: int, message: Message) -> bool:
    """Videoni vaqtincha yig'adi. Birinchi video bo'lsa True qaytaradi."""
    buf = PENDING_EPISODES.setdefault(user_id, [])
    buf.append((message.message_id, message.video.file_id))
    return len(buf) == 1


async def send_to_storage(file_id: str) -> str:
    """Videoni maxfiy saqlash kanaliga yuboradi (Telegram cheklovlariga chidamli)"""
    while True:
        try:
            sent = await bot.send_video(chat_id=SERIES_STORAGE_CHANNEL_ID, video=file_id)
            return sent.video.file_id
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)


async def save_pending_episodes(user_id: int, code: str, season: int, status_msg: Message):
    """Yig'ilgan videolarni yuborilgan tartibda 1, 2, 3... qilib saqlaydi.
    (saqlangan_soni, xato_matni yoki None) qaytaradi."""
    items = sorted(PENDING_EPISODES.pop(user_id, []))  # message_id bo'yicha = yuborilgan tartib
    total = len(items)
    start_number = get_next_episode_number(code, season)
    saved = 0
    try:
        for i, (_, file_id) in enumerate(items):
            storage_file_id = await send_to_storage(file_id)
            add_episode(code, season, start_number + i, storage_file_id)
            saved += 1
            if saved % 5 == 0 and saved != total:
                try:
                    await status_msg.edit_text(f"⏳ Saqlanmoqda... ({saved}/{total})")
                except Exception:
                    pass
            await asyncio.sleep(1.2)
    except Exception as e:
        # Saqlanmay qolganlarini qaytarib qo'yamiz - qayta urinib ko'rish mumkin bo'lsin
        PENDING_EPISODES[user_id] = items[saved:]
        return saved, str(e)
    return saved, None


# ============ ADMIN: SERIAL QO'SHISH ============
@dp.message(F.text == BTN_ADD_SERIES, F.chat.type == "private", default_state)
async def add_series_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    PENDING_EPISODES.pop(message.from_user.id, None)
    await message.answer("📺 <b>SERIAL QO'SHISH</b>\n\n🔢 Serial kodini kiriting:", parse_mode="HTML")
    await state.set_state(AddSeries.waiting_code)


@dp.message(AddSeries.waiting_code)
async def add_series_code(message: Message, state: FSMContext):
    code = message.text.strip()
    if code_exists(code):
        await message.answer(f"⚠️ Bu kod ({code}) band. Boshqa kod kiriting:")
        return
    await state.update_data(code=code)
    await message.answer("📅 Nechta mavsum bor? (raqam kiriting)")
    await state.set_state(AddSeries.waiting_seasons_count)


def season_upload_prompt(season: int) -> str:
    return (
        f"🎥 <b>{season}-mavsum</b>ning barcha qismlarini yuboring.\n\n"
        "Bir nechta videoni belgilab birdaniga (albom qilib) yoki birin-ketin yuborishingiz mumkin — "
        "bot ularni yuborilgan tartibda 1, 2, 3... deb raqamlaydi.\n\n"
        "Hammasi yuklanib bo'lgach, chiqadigan «✅ Mavsumni yakunlash» tugmasini bosing."
    )


@dp.message(AddSeries.waiting_seasons_count)
async def add_series_seasons_count(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    seasons_count = int(message.text.strip())
    if seasons_count < 1:
        await message.answer("⚠️ Kamida 1 ta mavsum bo'lishi kerak.")
        return
    await state.update_data(seasons_count=seasons_count, current_season=1)
    PENDING_EPISODES.pop(message.from_user.id, None)
    await message.answer(season_upload_prompt(1), parse_mode="HTML")
    await state.set_state(AddSeries.waiting_episode_video)


@dp.message(AddSeries.waiting_episode_video, F.video)
async def add_series_episode_video(message: Message, state: FSMContext):
    is_first = buffer_video(message.from_user.id, message)
    if is_first:
        await message.answer(
            "📥 Qismlar qabul qilinmoqda...\n\n"
            "Barcha videolar chatda ko'ringach, pastdagi tugmani bosing:",
            reply_markup=finish_keyboard("finish_season", "✅ Mavsumni yakunlash")
        )


@dp.message(AddSeries.waiting_episode_video)
async def add_series_episode_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.callback_query(F.data == "finish_season", AddSeries.waiting_episode_video)
async def finish_season(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if not is_admin(user_id):
        return
    if user_id in SAVING_USERS:
        await callback.answer("⏳ Hozir saqlanmoqda, kuting.", show_alert=True)
        return
    if not PENDING_EPISODES.get(user_id):
        await callback.answer("❌ Hali video yuborilmadi.", show_alert=True)
        return
    data = await state.get_data()
    code, season, seasons_total = data["code"], data["current_season"], data["seasons_count"]
    total = len(PENDING_EPISODES[user_id])
    await callback.answer()
    SAVING_USERS.add(user_id)
    try:
        await callback.message.edit_text(f"⏳ {total} ta qism saqlanmoqda...")
        saved, error = await save_pending_episodes(user_id, code, season, callback.message)
    finally:
        SAVING_USERS.discard(user_id)
    if error:
        await callback.message.edit_text(
            f"⚠️ {saved} ta qism saqlandi, lekin xato yuz berdi:\n{error}\n\n"
            "Saqlanmay qolgan videolar yig'ilgan, tugmani qayta bosib urinib ko'rishingiz mumkin.",
            reply_markup=finish_keyboard("finish_season", "🔁 Qayta urinish")
        )
        return
    await callback.message.edit_text(f"✅ {season}-mavsum saqlandi ({saved} ta qism).")
    if season < seasons_total:
        next_season = season + 1
        await state.update_data(current_season=next_season)
        await callback.message.answer(season_upload_prompt(next_season), parse_mode="HTML")
        return
    await ask_series_poster(callback.message.chat.id, state)


@dp.message(AddSeries.waiting_poster, F.photo)
async def add_series_poster(message: Message, state: FSMContext):
    await state.update_data(poster_file_id=message.photo[-1].file_id)
    await message.answer(
        "📝 Endi serial haqida ma'lumot kiriting.\n\n"
        "Masalan:\n🎬 Nomi\n📅 Yili\n🌐 Tili\n🎭 Janri\n⭐ Reytingi"
    )
    await state.set_state(AddSeries.waiting_info)


@dp.message(AddSeries.waiting_poster)
async def add_series_poster_wrong(message: Message):
    await message.answer("⚠️ Iltimos, rasm (poster) yuboring.")


@dp.message(AddSeries.waiting_info)
async def add_series_info(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("⚠️ Iltimos, serial haqida matn yuboring.")
        return
    await state.update_data(info=message.text)
    await ask_trailer_step(message.chat.id, state, kind="series")


@dp.message(AddSeries.waiting_trailer, F.video)
async def add_series_trailer_video(message: Message, state: FSMContext):
    try:
        sent = await bot.send_video(chat_id=SERIES_STORAGE_CHANNEL_ID, video=message.video.file_id)
        trailer_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Qisqa videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
        return
    await state.update_data(trailer_video_file_id=trailer_file_id)
    await message.answer(
        "✅ Qisqa video (treyler) qabul qilindi!\n\n💎 Bu serial qaysi turda bo'lsin?",
        reply_markup=content_level_keyboard("series_lvl")
    )
    await state.set_state(AddSeries.waiting_premium)


@dp.message(AddSeries.waiting_trailer)
async def add_series_trailer_text(message: Message, state: FSMContext):
    url = validate_trailer_url(message.text or "")
    if not url:
        await message.answer(
            "⚠️ Iltimos, qisqa video fayl yuboring, http/https treyler havolasini yozing "
            "yoki «⏭ O'tkazib yuborish» tugmasini bosing."
        )
        return
    await state.update_data(trailer_url=url)
    await message.answer(
        "✅ Treyler havola saqlandi!\n\n💎 Bu serial qaysi turda bo'lsin?",
        reply_markup=content_level_keyboard("series_lvl")
    )
    await state.set_state(AddSeries.waiting_premium)


@dp.callback_query(F.data == "trailer_skip:series", AddSeries.waiting_trailer)
async def add_series_trailer_skip(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.set_state(AddSeries.waiting_premium)
    await callback.message.edit_text(
        "💎 Bu serial qaysi turda bo'lsin?",
        reply_markup=content_level_keyboard("series_lvl")
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("series_lvl:"), AddSeries.waiting_premium)
async def add_series_save(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    level = int(callback.data.split(":")[1])
    if level not in CONTENT_LEVEL_NAMES:
        return
    data = await state.get_data()
    t_vid = data.get("trailer_video_file_id")
    t_url = data.get("trailer_url") or (data.get("tmdb_meta") or {}).get("trailer_url")
    info_with_footer = append_movie_footer(data["info"], data["code"], BOT_USERNAME, max_len=950)
    add_series(
        data["code"], data["poster_file_id"], info_with_footer, data["seasons_count"], level,
        meta=data.get("tmdb_meta"), trailer_video_file_id=t_vid, trailer_url=t_url,
    )
    await state.clear()
    await callback.message.edit_text(
        f"✅ Serial muvaffaqiyatli saqlandi! ({CONTENT_LEVEL_NAMES[level]})\n\n🔢 Kod: <b>{data['code']}</b>",
        parse_mode="HTML"
    )
    await callback.message.answer(
        "📢 Kanalga qanday e'lon qilaylik?",
        reply_markup=announce_choice_keyboard("series", data["code"], has_trailer=bool(t_vid))
    )
    await callback.answer()


@dp.message(AddSeries.waiting_premium)
async def add_series_premium_wrong(message: Message):
    await message.answer("⚠️ Iltimos, yuqoridagi tugmalardan birini bosing (yoki /restart).")


@dp.message(F.text == BTN_DEL_SERIES, F.chat.type == "private", default_state)
async def delete_series_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 O'chirmoqchi bo'lgan serialning kodini kiriting:")
    await state.set_state(DeleteSeries.waiting_code)


@dp.message(DeleteSeries.waiting_code)
async def delete_series_code(message: Message, state: FSMContext):
    code = message.text.strip()
    deleted = delete_series(code)
    await state.clear()
    if deleted:
        await message.answer(f"🗑 Kod <b>{code}</b> bo'yicha serial o'chirildi.", parse_mode="HTML")
    else:
        await message.answer(f"❌ Kod <b>{code}</b> bo'yicha serial topilmadi.", parse_mode="HTML")


# ============ ADMIN: QISM QO'SHISH / O'CHIRISH ============
@dp.message(F.text == BTN_ADD_EPISODE, F.chat.type == "private", default_state)
async def add_episode_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    PENDING_EPISODES.pop(message.from_user.id, None)
    await message.answer("🔢 Qaysi serialga qism qo'shmoqchisiz? Serial kodini kiriting:")
    await state.set_state(AddEpisode.waiting_code)


@dp.message(AddEpisode.waiting_code)
async def add_episode_code(message: Message, state: FSMContext):
    code = message.text.strip()
    series = get_series(code)
    if not series:
        await message.answer(f"❌ Bu kodli ({code}) serial topilmadi. Boshqa kod kiriting:")
        return
    await state.update_data(code=code, seasons_count=series["seasons_count"])
    await message.answer(f"📅 Qaysi mavsumga? (1 dan {series['seasons_count']} gacha):")
    await state.set_state(AddEpisode.waiting_season)


@dp.message(AddEpisode.waiting_season)
async def add_episode_season(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    season = int(message.text.strip())
    data = await state.get_data()
    if season < 1 or season > data["seasons_count"]:
        await message.answer(f"⚠️ Mavsum 1 dan {data['seasons_count']} gacha bo'lishi kerak. Qayta kiriting:")
        return
    next_ep = get_next_episode_number(data["code"], season)
    await state.update_data(season=season)
    PENDING_EPISODES.pop(message.from_user.id, None)
    await message.answer(
        f"🎥 Yangi qismlar <b>{season}-mavsum, {next_ep}-qismdan</b> boshlab qo'shiladi.\n\n"
        "Videolarni birdaniga (albom qilib) yoki birin-ketin yuboring. "
        "Hammasi yuklanib bo'lgach, chiqadigan «✅ Yakunlash» tugmasini bosing.",
        parse_mode="HTML"
    )
    await state.set_state(AddEpisode.waiting_video)


@dp.message(AddEpisode.waiting_video, F.video)
async def add_episode_video(message: Message, state: FSMContext):
    is_first = buffer_video(message.from_user.id, message)
    if is_first:
        await message.answer(
            "📥 Qismlar qabul qilinmoqda...\n\n"
            "Barcha videolar chatda ko'ringach, pastdagi tugmani bosing:",
            reply_markup=finish_keyboard("finish_add_episodes", "✅ Yakunlash")
        )


@dp.message(AddEpisode.waiting_video)
async def add_episode_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


async def _notify_series_subscribers(code: str, season: int, first_ep: int, last_ep: int):
    subs = get_content_subscribers("series", code)
    if not subs:
        return
    series = get_series(code)
    title = series["title"] if series else f"Kod #{code}"
    ep_range = f"{first_ep}-qism" if first_ep == last_ep else f"{first_ep}–{last_ep}-qismlar"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="▶️ Tomosha qilish", callback_data=f"ep:{code}:{season}:{first_ep}")],
    ])
    text = (
        "🔔 <b>Yangi qism chiqdi!</b>\n\n"
        f"📺 <b>{escape(title)}</b>\n"
        f"🆕 {season}-mavsum, {ep_range} botga yuklandi!"
    )
    for uid in subs:
        try:
            await bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 0.5)
            try:
                await bot.send_message(uid, text, parse_mode="HTML", reply_markup=kb)
            except Exception:
                pass
        except Exception:
            pass
        await asyncio.sleep(0.05)


@dp.callback_query(F.data == "finish_add_episodes", AddEpisode.waiting_video)
async def finish_add_episodes(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if not is_admin(user_id):
        return
    if user_id in SAVING_USERS:
        await callback.answer("⏳ Hozir saqlanmoqda, kuting.", show_alert=True)
        return
    if not PENDING_EPISODES.get(user_id):
        await callback.answer("❌ Hali video yuborilmadi.", show_alert=True)
        return
    data = await state.get_data()
    code, season = data["code"], data["season"]
    total = len(PENDING_EPISODES[user_id])
    first_number = get_next_episode_number(code, season)
    await callback.answer()
    SAVING_USERS.add(user_id)
    try:
        await callback.message.edit_text(f"⏳ {total} ta qism saqlanmoqda...")
        saved, error = await save_pending_episodes(user_id, code, season, callback.message)
    finally:
        SAVING_USERS.discard(user_id)
    if error:
        await callback.message.edit_text(
            f"⚠️ {saved} ta qism saqlandi, lekin xato yuz berdi:\n{error}\n\n"
            "Saqlanmay qolgan videolar yig'ilgan, tugmani qayta bosib urinib ko'rishingiz mumkin.",
            reply_markup=finish_keyboard("finish_add_episodes", "🔁 Qayta urinish")
        )
        return
    await state.clear()
    last_number = first_number + saved - 1
    await callback.message.edit_text(
        f"✅ {season}-mavsumga {saved} ta qism qo'shildi ({first_number}-qismdan {last_number}-qismgacha)."
    )
    if saved > 0:
        asyncio.create_task(_notify_series_subscribers(code, season, first_number, last_number))


@dp.message(F.text == BTN_DEL_EPISODE, F.chat.type == "private", default_state)
async def delete_episode_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 Qaysi serialdan qism o'chirmoqchisiz? Serial kodini kiriting:")
    await state.set_state(DeleteEpisode.waiting_code)


@dp.message(DeleteEpisode.waiting_code)
async def delete_episode_code(message: Message, state: FSMContext):
    code = message.text.strip()
    series = get_series(code)
    if not series:
        await message.answer(f"❌ Bu kodli ({code}) serial topilmadi. Boshqa kod kiriting:")
        return
    await state.update_data(code=code, seasons_count=series["seasons_count"])
    await message.answer(f"📅 Qaysi mavsumdan? (1 dan {series['seasons_count']} gacha):")
    await state.set_state(DeleteEpisode.waiting_season)


@dp.message(DeleteEpisode.waiting_season)
async def delete_episode_season(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    season = int(message.text.strip())
    data = await state.get_data()
    if season < 1 or season > data["seasons_count"]:
        await message.answer(f"⚠️ Mavsum 1 dan {data['seasons_count']} gacha bo'lishi kerak. Qayta kiriting:")
        return
    episodes = get_episodes(data["code"], season)
    if not episodes:
        await message.answer("❌ Bu mavsumda qismlar yo'q.")
        await state.clear()
        return
    numbers = ", ".join(str(ep["episode_number"]) for ep in episodes)
    await state.update_data(season=season)
    await message.answer(f"🔢 Mavjud qismlar: {numbers}\n\nO'chirmoqchi bo'lgan qism raqamini kiriting:")
    await state.set_state(DeleteEpisode.waiting_episode)


@dp.message(DeleteEpisode.waiting_episode)
async def delete_episode_number(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    episode = int(message.text.strip())
    data = await state.get_data()
    deleted = delete_episode(data["code"], data["season"], episode)
    await state.clear()
    if deleted:
        await message.answer(f"✂️ {data['season']}-mavsum, {episode}-qism o'chirildi.")
    else:
        await message.answer("❌ Bunday qism topilmadi.")


# ============ ADMIN: SERIAL BO'LIMI (ichki panel) ============
@dp.message(F.text == BTN_SERIES_MENU, F.chat.type == "private", default_state)
async def open_series_panel(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        "📺 <b>SERIAL BO'LIMI</b>\n\nKerakli amalni tanlang 👇",
        reply_markup=series_reply_panel(), parse_mode="HTML"
    )


@dp.message(F.text == BTN_BACK, F.chat.type == "private", default_state)
async def back_to_main_panel(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer("👑 <b>Admin panel</b>", reply_markup=admin_reply_panel(), parse_mode="HTML")


# ============ ADMIN: MAVSUM QO'SHISH ============
@dp.message(F.text == BTN_ADD_SEASON, F.chat.type == "private", default_state)
async def add_season_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    PENDING_EPISODES.pop(message.from_user.id, None)
    await message.answer("🔢 Qaysi serialga mavsum qo'shmoqchisiz? Serial kodini kiriting:")
    await state.set_state(AddSeason.waiting_code)


@dp.message(AddSeason.waiting_code)
async def add_season_code(message: Message, state: FSMContext):
    code = message.text.strip()
    series = get_series(code)
    if not series:
        await message.answer(f"❌ Bu kodli ({code}) serial topilmadi. Boshqa kod kiriting:")
        return
    new_season = series["seasons_count"] + 1
    # Oldingi yarim qolgan urinishdan qismlar qolgan bo'lsa, tozalab olamiz
    clear_season_episodes(code, new_season)
    PENDING_EPISODES.pop(message.from_user.id, None)
    await state.update_data(code=code, new_season=new_season)
    await message.answer(
        f"Serialda hozir {series['seasons_count']} ta mavsum bor. "
        f"Yangisi <b>{new_season}-mavsum</b> bo'ladi.\n\n" + season_upload_prompt(new_season),
        parse_mode="HTML"
    )
    await state.set_state(AddSeason.waiting_video)


@dp.message(AddSeason.waiting_video, F.video)
async def add_season_video(message: Message):
    if buffer_video(message.from_user.id, message):
        await message.answer(
            "📥 Qismlar qabul qilinmoqda...\n\n"
            "Barcha videolar chatda ko'ringach, pastdagi tugmani bosing:",
            reply_markup=finish_keyboard("finish_add_season", "✅ Mavsumni yakunlash")
        )


@dp.message(AddSeason.waiting_video)
async def add_season_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.callback_query(F.data == "finish_add_season", AddSeason.waiting_video)
async def finish_add_season(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    if not is_admin(user_id):
        return
    if user_id in SAVING_USERS:
        await callback.answer("⏳ Hozir saqlanmoqda, kuting.", show_alert=True)
        return
    if not PENDING_EPISODES.get(user_id):
        await callback.answer("❌ Hali video yuborilmadi.", show_alert=True)
        return
    data = await state.get_data()
    code, new_season = data["code"], data["new_season"]
    total = len(PENDING_EPISODES[user_id])
    await callback.answer()
    SAVING_USERS.add(user_id)
    try:
        await callback.message.edit_text(f"⏳ {total} ta qism saqlanmoqda...")
        saved, error = await save_pending_episodes(user_id, code, new_season, callback.message)
    finally:
        SAVING_USERS.discard(user_id)
    if error:
        await callback.message.edit_text(
            f"⚠️ {saved} ta qism saqlandi, lekin xato yuz berdi:\n{error}\n\n"
            "Saqlanmay qolgan videolar yig'ilgan, tugmani qayta bosib urinib ko'rishingiz mumkin.",
            reply_markup=finish_keyboard("finish_add_season", "🔁 Qayta urinish")
        )
        return
    # Qismlar to'liq saqlangandan keyingina mavsumlar sonini oshiramiz
    set_seasons_count(code, new_season)
    await state.clear()
    await callback.message.edit_text(
        f"✅ {new_season}-mavsum qo'shildi ({saved} ta qism).\n"
        f"Serialda endi jami {new_season} ta mavsum bor."
    )


# ============ ADMIN: MAVSUM O'CHIRISH ============
@dp.message(F.text == BTN_DEL_SEASON, F.chat.type == "private", default_state)
async def delete_season_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 Qaysi serialdan mavsum o'chirmoqchisiz? Serial kodini kiriting:")
    await state.set_state(DeleteSeason.waiting_code)


@dp.message(DeleteSeason.waiting_code)
async def delete_season_code(message: Message, state: FSMContext):
    code = message.text.strip()
    series = get_series(code)
    if not series:
        await message.answer(f"❌ Bu kodli ({code}) serial topilmadi. Boshqa kod kiriting:")
        return
    seasons_count = series["seasons_count"]
    if seasons_count < 2:
        await state.clear()
        await message.answer(
            "⚠️ Bu serialda faqat 1 ta mavsum bor. Butun serialni o'chirish uchun "
            "«🗑 Serial o'chirish» tugmasidan foydalaning."
        )
        return
    lines = "\n".join(
        f"{s}-mavsum — {get_episodes_count(code, s)} ta qism" for s in range(1, seasons_count + 1)
    )
    await state.update_data(code=code, seasons_count=seasons_count)
    await message.answer(f"📅 Mavjud mavsumlar:\n{lines}\n\nQaysi mavsumni o'chirmoqchisiz? Raqamini kiriting:")
    await state.set_state(DeleteSeason.waiting_season)


@dp.message(DeleteSeason.waiting_season)
async def delete_season_number(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    season = int(message.text.strip())
    data = await state.get_data()
    code, seasons_count = data["code"], data["seasons_count"]
    if season < 1 or season > seasons_count:
        await message.answer(f"⚠️ Mavsum 1 dan {seasons_count} gacha bo'lishi kerak. Qayta kiriting:")
        return
    episodes_count = get_episodes_count(code, season)
    shift_note = ""
    if season < seasons_count:
        shift_note = (
            f"\n\nUndan keyingi mavsumlar bir raqamga suriladi "
            f"(masalan, {season + 1}-mavsum {season}-mavsum bo'ladi)."
        )
    await state.update_data(season=season)
    await message.answer(
        f"⚠️ <b>{season}-mavsum</b> ({episodes_count} ta qism) o'chiriladi.{shift_note}\n\nTasdiqlaysizmi?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Ha, o'chirish", callback_data="del_season_yes")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="del_season_no")],
        ])
    )
    await state.set_state(DeleteSeason.waiting_confirm)


@dp.callback_query(F.data == "del_season_yes", DeleteSeason.waiting_confirm)
async def delete_season_yes(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    code, season, seasons_count = data["code"], data["season"], data["seasons_count"]
    removed = delete_season(code, season)
    await state.clear()
    await callback.message.edit_text(
        f"🗑 {season}-mavsum o'chirildi ({removed} ta qism).\n"
        f"Serialda endi {seasons_count - 1} ta mavsum bor."
    )
    await callback.answer()


@dp.callback_query(F.data == "del_season_no", DeleteSeason.waiting_confirm)
async def delete_season_no(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await state.clear()
    await callback.message.edit_text("❌ Bekor qilindi. Hech narsa o'chirilmadi.")
    await callback.answer()


@dp.message(DeleteSeason.waiting_confirm)
async def delete_season_confirm_wrong(message: Message):
    await message.answer("⚠️ Iltimos, yuqoridagi tugmalardan birini bosing (yoki /restart).")


# ============ ADMIN: PREMIUM BO'LIMI ============
@dp.message(F.text == BTN_PREMIUM_MENU, F.chat.type == "private", default_state)
async def open_premium_panel(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        "💎 <b>PREMIUM BO'LIMI</b>\n\nKerakli amalni tanlang 👇",
        reply_markup=premium_reply_panel(), parse_mode="HTML"
    )


# --- Premium berish ---
@dp.message(F.text == BTN_GRANT_PREMIUM, F.chat.type == "private", default_state)
async def grant_premium_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🆔 Premium beriladigan foydalanuvchining ID raqamini kiriting:")
    await state.set_state(GrantPremium.waiting_user_id)


@dp.message(GrantPremium.waiting_user_id)
async def grant_premium_user(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqamdan iborat ID kiriting.")
        return
    await state.update_data(target_id=int(message.text.strip()), tier=1)
    await message.answer(
        "💎 <b>Premium muddati</b>\n\nNecha kunga berilsin? Tugmadan tanlang yoki kun sonini yozing (masalan: <code>30</code>):",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=f"{d} kun", callback_data=f"gp_days:{d}") for d in PREMIUM_PLANS
        ]]),
    )
    await state.set_state(GrantPremium.waiting_days)


@dp.callback_query(F.data.startswith("gp_days:"), GrantPremium.waiting_days)
async def grant_premium_quick_days(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    days = int(callback.data.split(":")[1])
    data = await state.get_data()
    target_id = data["target_id"]
    new_expiry, new_tier = grant_premium(target_id, days, 1)
    await state.clear()
    note = ""
    try:
        await bot.send_message(
            target_id,
            f"🎁 Sizga {days} kunlik 💎 Premium berildi!\nTugash vaqti: {fmt_time(new_expiry)}"
        )
    except Exception:
        note = "\n\n(Foydalanuvchiga xabar yuborib bo'lmadi: u botni ishga tushirmagan yoki bloklagan.)"
    await callback.message.edit_text(
        f"✅ {target_id} ga {days} kunlik 💎 Premium berildi.\nTugaydi: {fmt_time(new_expiry)}{note}"
    )
    await callback.answer("✅ Berildi")


@dp.message(GrantPremium.waiting_days)
async def grant_premium_days(message: Message, state: FSMContext):
    text = message.text.strip()
    if not text.isdigit() or not (1 <= int(text) <= 3650):
        await message.answer("⚠️ 1 dan 3650 gacha butun son kiriting.")
        return
    days = int(text)
    data = await state.get_data()
    target_id, tier = data["target_id"], data["tier"]
    new_expiry, new_tier = grant_premium(target_id, days, tier)
    await state.clear()
    label = tier_label(new_tier)
    note = ""
    try:
        await bot.send_message(
            target_id,
            f"🎁 Sizga {days} kunlik 💎 Premium ({label}) berildi!\nTugash vaqti: {fmt_time(new_expiry)}"
        )
    except Exception:
        note = "\n\n(Foydalanuvchiga xabar yuborib bo'lmadi: u botni ishga tushirmagan yoki bloklagan.)"
    await message.answer(
        f"✅ {target_id} ga {days} kunlik {label} berildi.\nTugaydi: {fmt_time(new_expiry)}{note}"
    )


# --- Premium olib tashlash ---
@dp.message(F.text == BTN_REVOKE_PREMIUM, F.chat.type == "private", default_state)
async def revoke_premium_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🆔 Premiumi olib tashlanadigan foydalanuvchining ID raqamini kiriting:")
    await state.set_state(RevokePremium.waiting_user_id)


@dp.message(RevokePremium.waiting_user_id)
async def revoke_premium_id(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqamdan iborat ID kiriting.")
        return
    target_id = int(message.text.strip())
    removed = revoke_premium(target_id)
    await state.clear()
    if removed:
        await message.answer(f"➖ {target_id} ning premiumi olib tashlandi.")
    else:
        await message.answer(f"ℹ️ {target_id} da premium yo'q edi.")


# --- Premium holati ---
@dp.message(F.text == BTN_CHECK_PREMIUM, F.chat.type == "private", default_state)
async def check_premium_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🆔 Holatini ko'rmoqchi bo'lgan foydalanuvchining ID raqamini kiriting:")
    await state.set_state(CheckPremium.waiting_user_id)


@dp.message(CheckPremium.waiting_user_id)
async def check_premium_id(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqamdan iborat ID kiriting.")
        return
    target_id = int(message.text.strip())
    await state.clear()
    info = get_premium_info(target_id)
    if info is None:
        await message.answer(f"ℹ️ {target_id} da premium bo'lmagan.")
    elif info[0] > int(time.time()):
        await message.answer(f"💎 {target_id}: {tier_label(info[1])} FAOL.\nTugaydi: {fmt_time(info[0])}")
    else:
        await message.answer(f"⌛ {target_id}: {tier_label(info[1])} muddati tugagan ({fmt_time(info[0])}).")


# --- Kontent darajasini o'zgartirish (Oddiy / Standart / VIP / Ultra) ---
@dp.message(F.text == BTN_TOGGLE_CONTENT, F.chat.type == "private", default_state)
async def toggle_content_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 Turini o'zgartirmoqchi bo'lgan kino yoki serial kodini kiriting:")
    await state.set_state(ToggleContent.waiting_code)


@dp.message(ToggleContent.waiting_code)
async def toggle_content_code(message: Message, state: FSMContext):
    code = message.text.strip()
    movie = get_movie(code)
    series = get_series(code)
    if movie:
        kind, item, label = "movie", movie, "Kino"
    elif series:
        kind, item, label = "series", series, "Serial"
    else:
        await message.answer(f"❌ Bu kodli ({code}) kino yoki serial topilmadi. Boshqa kod kiriting:")
        return
    await state.update_data(kind=kind, code=code, label=label)
    await message.answer(
        f"{label} {code}: hozirgi tur — {CONTENT_LEVEL_NAMES[item['premium_level']]}\n\nYangi turni tanlang:",
        reply_markup=content_level_keyboard("cl_set")
    )
    await state.set_state(ToggleContent.waiting_level)


@dp.callback_query(F.data.startswith("cl_set:"), ToggleContent.waiting_level)
async def toggle_content_level(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    level = int(callback.data.split(":")[1])
    if level not in CONTENT_LEVEL_NAMES:
        return
    data = await state.get_data()
    set_content_level(data["kind"], data["code"], level)
    await state.clear()
    await callback.message.edit_text(f"✅ {data['label']} {data['code']} endi: {CONTENT_LEVEL_NAMES[level]}")
    await callback.answer()


@dp.message(ToggleContent.waiting_level)
async def toggle_content_level_wrong(message: Message):
    await message.answer("⚠️ Iltimos, yuqoridagi tugmalardan birini bosing (yoki /restart).")


# ============ REKLAMA (E'LON) TANLOVI ============
def announce_caption(item: dict, code: str) -> str:
    """Kanal e'loni matni: kino ma'lumoti + avtomatik kino kodi va bot manzili (Telegram limiti: 1024 belgi)."""
    label = premium_label(item)
    return append_movie_footer(label + (item.get("info") or ""), code, BOT_USERNAME, max_len=1024)


def _announce_post_keyboard(content_type: str, code: str, item: dict | None = None,
                            include_trailer: bool = True, for_channel: bool = False) -> InlineKeyboardMarkup:
    deep_link = f"https://t.me/{BOT_USERNAME}?start={code}"
    label = "Filmni" if content_type == "movie" else "Serialni"
    rows = [[InlineKeyboardButton(text=f"🎬 {label} tomosha qilish", url=deep_link)]]
    if include_trailer and _has_any_trailer(item):
        if item.get("trailer_video_file_id"):
            rows.append([InlineKeyboardButton(
                text="🎞 Qisqa video (treyler)",
                url=f"https://t.me/{BOT_USERNAME}?start=tr_{code}",
            )])
        elif item.get("trailer_url"):
            rows.append([InlineKeyboardButton(text="▶️ Treyler (YouTube)", url=item["trailer_url"])])
    if for_channel:
        # Telegram kanal postlarida switch_inline_query taqiqlangan — share/url tugmasidan foydalanamiz
        title = ((item or {}).get("title") or "").strip() or f"Kod #{code}"
        share_text = f"🎬 {title}\n🔢 Kino kodi: {code}"
        share_url = f"https://t.me/share/url?url={quote(deep_link)}&text={quote(share_text)}"
        rows.append([InlineKeyboardButton(text="📤 Ulashish", url=share_url)])
    else:
        rows.append([InlineKeyboardButton(text="📤 Ulashish", switch_inline_query=f"share_{code}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _broadcast_announcement(send_fn) -> tuple[int, list[str]]:
    """E'lonni admin paneldan qo'shilgan barcha kanallarga yuboradi. (yuborilgan_soni, xatolar) qaytaradi."""
    channels = list_announce_channels()
    if not channels:
        return 0, ["NO_CHANNELS"]
    sent = 0
    errors: list[str] = []
    for ch in channels:
        try:
            await send_fn(ch["chat_id"])
            sent += 1
        except Exception as e:
            errors.append(f"• {escape(ch['title'])}: {escape(str(e)[:120])}")
    return sent, errors


def _format_announce_report(kind_label: str, sent: int, errors: list[str]) -> str:
    if errors == ["NO_CHANNELS"]:
        return (
            "⚠️ Hozircha e'lon kanali qo'shilmagan!\n\n"
            "Admin paneldagi <b>«📡 E'lon kanallari»</b> tugmasi orqali "
            "xohlagancha kanal qo'shib, qayta urinib ko'ring."
        )
    total = sent + len(errors)
    if not errors:
        return f"✅ {kind_label} {sent}/{total} ta kanalga e'lon qilindi!"
    err_block = "\n".join(errors)
    return f"⚠️ {kind_label} {sent}/{total} ta kanalga yuborildi.\n\nXatolar:\n{err_block}"


@dp.callback_query(F.data.startswith("announce_video:"))
async def announce_video_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    _, content_type, code = callback.data.split(":")
    if not list_announce_channels():
        await callback.message.edit_text(
            _format_announce_report("Video", 0, ["NO_CHANNELS"]),
            parse_mode="HTML",
        )
        await callback.answer()
        return
    item = get_movie(code) if content_type == "movie" else get_series(code)
    if item and item.get("trailer_video_file_id"):
        caption = announce_caption(item, code)
        kb = _announce_post_keyboard(content_type, code, item, include_trailer=False, for_channel=True)
        sent, errors = await _broadcast_announcement(
            lambda cid: bot.send_video(
                chat_id=cid,
                video=item["trailer_video_file_id"],
                caption=caption,
                parse_mode="HTML",
                reply_markup=kb,
            )
        )
        await callback.message.edit_text(_format_announce_report("Saqlangan video", sent, errors), parse_mode="HTML")
        await callback.answer()
        return
    await state.update_data(announce_type=content_type, announce_code=code)
    await state.set_state(AnnouncePromo.waiting_video)
    await callback.message.edit_text("🎥 Qisqacha (reklama) videoni yuboring:")
    await callback.answer()


@dp.message(AnnouncePromo.waiting_video, F.video)
async def announce_video_receive(message: Message, state: FSMContext):
    data = await state.get_data()
    content_type, code = data["announce_type"], data["announce_code"]
    await state.clear()
    item = get_movie(code) if content_type == "movie" else get_series(code)
    if not item:
        await message.answer("❌ Topilmadi.")
        return
    caption = announce_caption(item, code)
    kb = _announce_post_keyboard(content_type, code, item, include_trailer=False, for_channel=True)
    sent, errors = await _broadcast_announcement(
        lambda cid: bot.send_video(
            chat_id=cid, video=message.video.file_id,
            caption=caption, parse_mode="HTML", reply_markup=kb,
        )
    )
    await message.answer(_format_announce_report("Video", sent, errors), parse_mode="HTML")


@dp.message(AnnouncePromo.waiting_video)
async def announce_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.callback_query(F.data.startswith("announce_photo:"))
async def announce_photo(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    _, content_type, code = callback.data.split(":")
    item = get_movie(code) if content_type == "movie" else get_series(code)
    if not item or not item.get("poster_file_id"):
        await callback.answer("❌ Poster topilmadi.", show_alert=True)
        return
    caption = announce_caption(item, code)
    kb = _announce_post_keyboard(content_type, code, item, include_trailer=True, for_channel=True)
    sent, errors = await _broadcast_announcement(
        lambda cid: bot.send_photo(
            chat_id=cid, photo=item["poster_file_id"],
            caption=caption, parse_mode="HTML", reply_markup=kb,
        )
    )
    await callback.message.edit_text(_format_announce_report("Rasm", sent, errors), parse_mode="HTML")
    await callback.answer()


@dp.callback_query(F.data == "announce_skip")
async def announce_skip(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.edit_text("🚫 Kanalga e'lon qilinmadi.")
    await callback.answer()


# ============ STATISTIKA ============
@dp.message(F.text == BTN_STATS, F.chat.type == "private", default_state)
async def panel_stats(message: Message):
    if not is_admin(message.from_user.id):
        return
    movies_total, series_total, users_total = count_movies(), count_series(), count_users()
    premium_total = count_active_premium()
    pay_count = count_approved_requests()
    pending_count = count_pending_requests()
    stars_count, stars_total = get_payments_summary()
    ad = get_ad()
    ad_line = f"📣 Joriy reklamadan o'tganlar: <b>{count_ad_passed(ad['version'])}</b>\n" if ad else ""
    ann_lines = []
    for ch in list_announce_channels():
        try:
            cnt = await bot.get_chat_member_count(ch["chat_id"])
        except Exception:
            cnt = "—"
        ann_lines.append(f"📡 {escape(ch['title'])}: <b>{cnt}</b>")
    if ann_lines:
        channels_block = "\n".join(ann_lines)
    else:
        channels_block = "📡 E'lon kanallari: <b>0</b> ta («📡 E'lon kanallari» dan qo'shing)"
    top_data = get_top_content(limit=5, offset=0)
    top_lines = [
        f"  {idx}. {escape(it['title'])} [<code>{escape(it['code'])}</code>] — 👁 <b>{it['views']}</b>"
        for idx, it in enumerate(top_data["items"], start=1)
        if it["views"] > 0
    ]
    top_block = ("\n\n🔥 <b>Eng ko'p ko'rilganlar:</b>\n" + "\n".join(top_lines)) if top_lines else ""
    await message.answer(
        "📊 <b>Statistika</b>\n\n"
        f"🎬 Filmlar soni: <b>{movies_total}</b>\n"
        f"📺 Seriallar soni: <b>{series_total}</b>\n"
        f"👥 Bot foydalanuvchilari: <b>{users_total}</b>\n"
        f"💎 Faol premium: <b>{premium_total}</b> ta\n"
        f"💳 Tasdiqlangan cheklar: <b>{pay_count}</b> ta\n"
        f"⭐ Telegram Stars to'lovlar: <b>{stars_count}</b> ta (<b>{stars_total} ⭐</b>)\n"
        f"{TOKEN_EMOJI} Hamyonlardagi tokenlar: <b>{get_total_tokens()}</b>\n"
        f"🎬 Kutayotgan premium buyurtmalar: <b>{count_pending_orders()}</b>\n"
        f"⏳ Kutayotgan cheklar: <b>{pending_count}</b> ta\n"
        f"{ad_line}"
        f"{channels_block}"
        f"{top_block}",
        parse_mode="HTML"
    )


# ============ ADMIN: KONTENTNI TAHRIRLASH ============
EDIT_FIELD_PROMPTS = {
    "info": "📝 Yangi tavsif matnini yuboring:",
    "poster_file_id": "🖼 Yangi poster rasmini yuboring:",
    "video_file_id": "🎬 Yangi asosiy video faylni yuboring:",
    "hd_video_file_id": "🎞 Yangi 1080p video faylni yuboring:",
    "trailer_video_file_id": "🎞 Yangi qisqa video (treyler) faylini yuboring:",
    "trailer_url": "🔗 Treyler havolasini (YouTube / https://...) yuboring:",
    "title": "🏷 Qisqa nomni yuboring (masalan: Interstellar):",
    "year": "📅 Chiqqan yilini yuboring (masalan: 2024):",
    "genres": "🎭 Janrlarni vergul bilan yuboring (masalan: Fantastika, Drama):",
    "language": "🌐 Tilini yuboring (masalan: O'zbekcha):",
    "rating_imdb": "⭐ IMDb reytingini yuboring (masalan: 8.6):",
}


def _edit_fields_keyboard(kind: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🤖 TMDB dan yangilash (avto)", callback_data="ec_tmdb")],
        [InlineKeyboardButton(text="📝 Tavsif (info)", callback_data="ec_fld:info"),
         InlineKeyboardButton(text="🖼 Poster", callback_data="ec_fld:poster_file_id")],
        [InlineKeyboardButton(text="🎞 Qisqa video (treyler)", callback_data="ec_fld:trailer_video_file_id"),
         InlineKeyboardButton(text="🔗 Treyler havola", callback_data="ec_fld:trailer_url")],
        [InlineKeyboardButton(text="🏷 Nomi", callback_data="ec_fld:title"),
         InlineKeyboardButton(text="📅 Yili", callback_data="ec_fld:year")],
        [InlineKeyboardButton(text="🎭 Janri", callback_data="ec_fld:genres"),
         InlineKeyboardButton(text="🌐 Tili", callback_data="ec_fld:language")],
        [InlineKeyboardButton(text="⭐ IMDb reyting", callback_data="ec_fld:rating_imdb")],
    ]
    if kind == "movie":
        rows.append([
            InlineKeyboardButton(text="🎬 Asosiy video", callback_data="ec_fld:video_file_id"),
            InlineKeyboardButton(text="🎞 1080p video", callback_data="ec_fld:hd_video_file_id"),
        ])
    rows.append([InlineKeyboardButton(text="❌ Bekor qilish", callback_data="ec_cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(F.text == BTN_EDIT_CONTENT, F.chat.type == "private", default_state)
async def edit_content_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("✏️ <b>KONTENT TAHRIRLASH</b>\n\n🔢 Kino yoki serial kodini kiriting (bekor qilish: /restart):",
                         parse_mode="HTML")
    await state.set_state(EditContent.waiting_code)


@dp.message(EditContent.waiting_code)
async def edit_content_code(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("⚠️ Iltimos, kodni matn ko'rinishida kiriting (yoki /restart).")
        return
    code = message.text.strip()
    movie = get_movie(code)
    if movie:
        kind, item = "movie", movie
    else:
        series = get_series(code)
        if not series:
            await message.answer("❌ Bunday kodli kino yoki serial topilmadi. Qayta urinib ko'ring (yoki /restart):")
            return
        kind, item = "series", series
    title = extract_title(item["info"], code)
    await state.update_data(edit_kind=kind, edit_code=code)
    await state.set_state(EditContent.waiting_field)
    kind_txt = "🎬 Kino" if kind == "movie" else "📺 Serial"
    await message.answer(
        f"{kind_txt}: <b>{escape(title)}</b> [<code>{escape(code)}</code>]\n\n"
        "Qaysi qismini o'zgartiramiz?",
        parse_mode="HTML",
        reply_markup=_edit_fields_keyboard(kind)
    )


@dp.callback_query(F.data == "ec_cancel", StateFilter(EditContent.waiting_field, EditContent.waiting_value))
async def edit_content_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("🚫 Kontent tahrirlash bekor qilindi.")
    await callback.answer()


@dp.callback_query(F.data == "ec_tmdb", EditContent.waiting_field)
async def edit_content_tmdb_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    if not TMDB_API_KEY:
        await callback.answer(
            "ℹ️ .env faylida TMDB_API_KEY o'rnatilmagan.",
            show_alert=True,
        )
        return
    data = await state.get_data()
    kind = data.get("edit_kind", "movie")
    await state.update_data(tmdb_kind=kind, tmdb_mode="edit", tmdb_candidates=[])
    await state.set_state(TmdbLookup.waiting_query)
    await callback.answer()
    await callback.message.answer(
        "🤖 <b>TMDB dan yangilash</b>\n\n"
        "Kino/serial nomini (masalan: <code>Interstellar 2014</code>), TMDB ID sini yoki havolasini yozing.\n"
        "<i>Yuklangan qisqa video saqlanib qoladi.</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="tmdb_manual")],
        ]),
    )


@dp.callback_query(F.data.startswith("ec_fld:"), EditContent.waiting_field)
async def edit_content_field(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    field = callback.data.split(":", 1)[1]
    if field not in EDIT_FIELD_PROMPTS:
        return
    await state.update_data(edit_field=field)
    await state.set_state(EditContent.waiting_value)
    await callback.message.edit_text(
        f"{EDIT_FIELD_PROMPTS[field]}\n\n<i>Bekor qilish: /restart</i>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(EditContent.waiting_field)
async def edit_content_field_wrong(message: Message):
    await message.answer("⚠️ Iltimos, yuqoridagi tugmalardan birini tanlang (yoki /restart).")


@dp.message(EditContent.waiting_value)
async def edit_content_save(message: Message, state: FSMContext):
    data = await state.get_data()
    kind, code, field = data["edit_kind"], data["edit_code"], data["edit_field"]
    if field in ("info", "title", "genres", "language"):
        if not message.text:
            await message.answer("⚠️ Iltimos, matn yuboring.")
            return
        value = message.text.strip()
        if field == "info":
            value = append_movie_footer(value, code, BOT_USERNAME, max_len=950)
    elif field == "year":
        if not message.text or not message.text.strip().isdigit():
            await message.answer("⚠️ Iltimos, yilni raqamda kiriting (masalan: 2024).")
            return
        value = int(message.text.strip())
    elif field == "rating_imdb":
        try:
            value = float((message.text or "").strip().replace(",", "."))
            if not (0 < value <= 10.0):
                raise ValueError
        except ValueError:
            await message.answer("⚠️ Iltimos, 0.1 dan 10.0 gacha son kiriting (masalan: 8.4).")
            return
    elif field == "trailer_url":
        url = validate_trailer_url(message.text or "")
        if not url:
            await message.answer("⚠️ Iltimos, http:// yoki https:// bilan boshlanadigan to'g'ri havola yuboring.")
            return
        value = url
    elif field == "poster_file_id":
        if not message.photo:
            await message.answer("⚠️ Iltimos, rasm (poster) yuboring.")
            return
        value = message.photo[-1].file_id
    else:
        if not message.video:
            await message.answer("⚠️ Iltimos, video fayl yuboring.")
            return
        storage_id = SERIES_STORAGE_CHANNEL_ID if (kind == "series" and field == "trailer_video_file_id") else MOVIE_STORAGE_CHANNEL_ID
        item = get_movie(code) if kind == "movie" else get_series(code)
        storage_caption = None
        if item:
            if field == "hd_video_file_id":
                q_label = "1080p Full HD"
            elif field == "trailer_video_file_id":
                q_label = "Treyler"
            elif kind == "movie" and item.get("hd_video_file_id"):
                q_label = "720p"
            else:
                q_label = None
            storage_caption = format_storage_caption(item["info"], code, BOT_USERNAME, quality=q_label, max_len=1024)
        try:
            sent = await bot.send_video(
                chat_id=storage_id,
                video=message.video.file_id,
                caption=storage_caption,
                parse_mode="HTML" if storage_caption else None,
            )
            value = sent.video.file_id
        except Exception as e:
            await message.answer(f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
            return

    ok = update_content_field(kind, code, field, value)
    await state.clear()
    if ok:
        await message.answer(f"✅ Kod <b>{escape(code)}</b> muvaffaqiyatli yangilandi!", parse_mode="HTML")
    else:
        await message.answer("❌ Yangilab bo'lmadi (kontent topilmadi).")


# ============ REKLAMA (BROADCAST) ============
@dp.message(F.text == BTN_BROADCAST, F.chat.type == "private", default_state)
async def broadcast_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("📢 Yubormoqchi bo'lgan xabaringizni yuboring (matn, rasm yoki video).")
    await state.set_state(Broadcast.waiting_content)


@dp.message(Broadcast.waiting_content)
async def broadcast_send(message: Message, state: FSMContext):
    await state.clear()
    premium_ids = get_active_premium_ids()
    all_users = get_all_users()
    users = [u for u in all_users if u not in premium_ids]
    skipped = len(all_users) - len(users)
    sent_count, failed_count = 0, 0
    status_msg = await message.answer(f"📤 Yuborilmoqda... (0/{len(users)})")
    for i, user_id in enumerate(users, start=1):
        try:
            await message.copy_to(chat_id=user_id)
            sent_count += 1
        except Exception:
            failed_count += 1
            remove_user(user_id)
        if i % 20 == 0:
            await status_msg.edit_text(f"📤 Yuborilmoqda... ({i}/{len(users)})")
            await asyncio.sleep(0.5)
    await status_msg.edit_text(
        f"✅ Reklama yuborildi!\n\n✔️ Muvaffaqiyatli: {sent_count}\n❌ Yuborilmadi: {failed_count}\n"
        f"💎 Premium (o'tkazib yuborildi): {skipped}"
    )


# ============ QIDIRUV, KATALOG, TASODIFIY VA SEVIMLILAR ============
def _content_list_markup(items: list, page: int, total: int, page_size: int, page_prefix: str,
                         show_views: bool = False) -> InlineKeyboardMarkup:
    rows = []
    for item in items:
        icon = "🎬" if item["kind"] == "movie" else "📺"
        lock = " 🔒" if item["premium_level"] > 0 else ""
        views_txt = f" (👁 {item.get('views', 0)})" if show_views else ""
        label = f"{icon}{lock} {item['title']} [{item['code']}]{views_txt}"
        rows.append([InlineKeyboardButton(text=label[:60], callback_data=f"pick:{item['code']}")])
    total_pages = max(1, (total + page_size - 1) // page_size)
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"{page_prefix}:{page - 1}"))
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"{page_prefix}:{page + 1}"))
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send_or_edit_list(target, text: str, kb: InlineKeyboardMarkup):
    if isinstance(target, CallbackQuery):
        try:
            await target.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await target.message.answer(text, parse_mode="HTML", reply_markup=kb)
        await target.answer()
    else:
        await target.answer(text, parse_mode="HTML", reply_markup=kb)


async def _show_catalog(target, user_id: int, page: int = 0):
    data = get_latest_content(limit=LIST_PAGE_SIZE, offset=page * LIST_PAGE_SIZE)
    total, items = data["total"], data["items"]
    if not total:
        msg = "📂 Hozircha bazada kino yoki serial yo'q."
        if isinstance(target, CallbackQuery):
            await target.answer(msg, show_alert=True)
        else:
            await target.answer(msg)
        return
    if not items and page > 0:
        page = 0
        items = get_latest_content(limit=LIST_PAGE_SIZE, offset=0)["items"]
    kb = _content_list_markup(items, page, total, LIST_PAGE_SIZE, "cat")
    await _send_or_edit_list(
        target,
        f"🆕 <b>Oxirgi qo'shilgan kino va seriallar</b> (jami: {total})\n\nKeraklisini tanlang:",
        kb
    )


async def _show_favorites(target, user_id: int, page: int = 0):
    data = get_favorites(user_id, limit=LIST_PAGE_SIZE, offset=page * LIST_PAGE_SIZE)
    total, items = data["total"], data["items"]
    if not total:
        msg = "💔 Sevimlilar ro'yxatingiz bo'sh.\n\nIstalgan kino yoki serial ostidagi «❤️ Sevimlilarga qo'shish» tugmasini bosing."
        if isinstance(target, CallbackQuery):
            await target.answer("💔 Sevimlilar ro'yxatingiz bo'sh.", show_alert=True)
        else:
            await target.answer(msg)
        return
    if not items and page > 0:
        page = 0
        items = get_favorites(user_id, limit=LIST_PAGE_SIZE, offset=0)["items"]
    kb = _content_list_markup(items, page, total, LIST_PAGE_SIZE, "fav_list")
    await _send_or_edit_list(
        target,
        f"❤️ <b>Sevimlilar ro'yxati</b> (jami: {total})\n\nKeraklisini tanlang:",
        kb
    )


async def _deliver_random(chat_id: int, user_id: int):
    if not await pass_gate(chat_id, user_id):
        return
    item = get_random_content()
    if not item:
        await bot.send_message(chat_id, "📂 Hozircha bazada kino yoki serial yo'q.")
        return
    await deliver_content_private(chat_id, item["code"], user_id)


@dp.message(F.text == BTN_CATALOG, F.chat.type == "private", default_state)
async def catalog_button(message: Message):
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    await _show_catalog(message, message.from_user.id, page=0)


@dp.callback_query(F.data.startswith("cat:"))
async def catalog_page_callback(callback: CallbackQuery):
    if not await pass_gate(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    page = int(callback.data.split(":", 1)[1])
    await _show_catalog(callback, callback.from_user.id, page=page)


async def _show_top(target, page: int = 0):
    data = get_top_content(limit=LIST_PAGE_SIZE, offset=page * LIST_PAGE_SIZE)
    total, items = data["total"], data["items"]
    if not total:
        msg = "📂 Hozircha bazada kino yoki serial yo'q."
        if isinstance(target, CallbackQuery):
            await target.answer(msg, show_alert=True)
        else:
            await target.answer(msg)
        return
    if not items and page > 0:
        page = 0
        items = get_top_content(limit=LIST_PAGE_SIZE, offset=0)["items"]
    kb = _content_list_markup(items, page, total, LIST_PAGE_SIZE, "top", show_views=True)
    await _send_or_edit_list(
        target,
        "🔥 <b>Eng ko'p ko'rilgan kino va seriallar</b>\n\nKeraklisini tanlang:",
        kb
    )


@dp.message(F.text == BTN_TOP, F.chat.type == "private", default_state)
async def top_button(message: Message):
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    await _show_top(message, page=0)


@dp.callback_query(F.data.startswith("top:"))
async def top_page_callback(callback: CallbackQuery):
    if not await pass_gate(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    page = int(callback.data.split(":", 1)[1])
    await _show_top(callback, page=page)


@dp.message(F.text == BTN_FAVORITES, F.chat.type == "private", default_state)
async def favorites_button(message: Message):
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    await _show_favorites(message, message.from_user.id, page=0)


@dp.callback_query(F.data.startswith("fav_list:"))
async def favorites_page_callback(callback: CallbackQuery):
    if not await pass_gate(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    page = int(callback.data.split(":", 1)[1])
    await _show_favorites(callback, callback.from_user.id, page=page)


@dp.message(F.text == BTN_RANDOM, F.chat.type == "private", default_state)
async def random_button(message: Message):
    await _deliver_random(message.chat.id, message.from_user.id)


@dp.callback_query(F.data == "rand_content")
async def random_callback(callback: CallbackQuery):
    await callback.answer("🎲 Tanlanmoqda...")
    await _deliver_random(callback.message.chat.id, callback.from_user.id)


@dp.callback_query(F.data.startswith("pick:"))
async def pick_content_callback(callback: CallbackQuery):
    code = callback.data.split(":", 1)[1]
    if not await pass_gate(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    await callback.answer("📥 Yuborilmoqda...")
    await deliver_content_private(callback.message.chat.id, code, callback.from_user.id)


@dp.callback_query(F.data.startswith("srch:"))
async def search_page_callback(callback: CallbackQuery):
    cached = SEARCH_CACHE.get(callback.from_user.id)
    if not cached:
        await callback.answer("🔍 Qidiruv natijasi eskirgan. Qaytadan nom yozing.", show_alert=True)
        return
    query, results = cached
    page = int(callback.data.split(":", 1)[1])
    total = len(results)
    total_pages = max(1, (total + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    items = results[page * LIST_PAGE_SIZE:(page + 1) * LIST_PAGE_SIZE]
    kb = _content_list_markup(items, page, total, LIST_PAGE_SIZE, "srch")
    await _send_or_edit_list(
        callback,
        f"🔍 <b>«{escape(query)}»</b> bo'yicha topildi: <b>{total}</b> ta\n\nKeraklisini tanlang:",
        kb
    )


def _inline_share_result(kind: str, item: dict, code: str):
    """Ulashish tugmasi bosilganda to'liq post (rasm + ma'lumot + tugmalar) qaytaradi."""
    caption = append_movie_footer(premium_label(item) + (item.get("info") or ""), code, BOT_USERNAME, max_len=1024)
    kb = _announce_post_keyboard(kind, code, item, include_trailer=True)
    poster_id = item.get("poster_file_id")
    if poster_id:
        return InlineQueryResultCachedPhoto(
            id=f"share_{kind}_{code}",
            photo_file_id=poster_id,
            title=item.get("title") or f"Kod #{code}",
            description=f"Kod: {code} — postni tugmalari bilan ulashish",
            caption=caption,
            parse_mode="HTML",
            reply_markup=kb,
        )
    return InlineQueryResultArticle(
        id=f"share_{kind}_{code}",
        title=item.get("title") or f"Kod #{code}",
        description=f"Kod: {code} — postni tugmalari bilan ulashish",
        input_message_content=InputTextMessageContent(message_text=caption, parse_mode="HTML"),
        reply_markup=kb,
    )


@dp.inline_query()
async def inline_search_handler(inline_query: InlineQuery):
    q = (inline_query.query or "").strip()
    if q.lower().startswith("share_"):
        share_code = q[6:].strip()
        movie = get_movie(share_code)
        series = get_series(share_code)
        if movie:
            await inline_query.answer(
                [_inline_share_result("movie", movie, share_code)],
                cache_time=10, is_personal=False,
            )
            return
        if series:
            await inline_query.answer(
                [_inline_share_result("series", series, share_code)],
                cache_time=10, is_personal=False,
            )
            return
        await inline_query.answer([], cache_time=5, is_personal=False)
        return

    if q:
        items = search_content(q, limit=20)
    else:
        items = get_latest_content(limit=15, offset=0)["items"]
    results = []
    for item in items:
        code = item["code"]
        kind_icon = "🎬 Kino" if item["kind"] == "movie" else "📺 Serial"
        level_txt = CONTENT_LEVEL_NAMES.get(item["premium_level"], "🆓 Oddiy")
        desc = f"Kod: {code} • {kind_icon} • {level_txt}"
        full_item = get_movie(code) if item["kind"] == "movie" else get_series(code)
        kb = _announce_post_keyboard(item["kind"], code, full_item or item, include_trailer=True) if BOT_USERNAME else None
        msg_text = append_movie_footer(
            (full_item or item).get("info") or f"{kind_icon} | <b>{escape(item['title'])}</b>",
            code, BOT_USERNAME, max_len=1024,
        )
        poster_id = (full_item or item).get("poster_file_id")
        if poster_id:
            results.append(
                InlineQueryResultCachedPhoto(
                    id=f"{item['kind']}_{code}",
                    photo_file_id=poster_id,
                    title=f"{item['title']} [{code}]",
                    description=desc,
                    caption=msg_text,
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            )
        else:
            results.append(
                InlineQueryResultArticle(
                    id=f"{item['kind']}_{code}",
                    title=f"{item['title']} [{code}]",
                    description=desc,
                    input_message_content=InputTextMessageContent(message_text=msg_text, parse_mode="HTML"),
                    reply_markup=kb,
                )
            )
    await inline_query.answer(results, cache_time=10, is_personal=False)


@dp.message(
    F.chat.type == "private",
    default_state,
    F.text,
    ~F.text.startswith("/"),
    ~F.text.in_(ALL_PANEL_BUTTONS),
    ~F.text.regexp(r"^\d+$"),
)
async def text_search_private(message: Message):
    text = message.text.strip()
    if text in ALL_PANEL_BUTTONS:
        return
    if len(text) < 2:
        await message.answer("🔍 Qidirish uchun kamida 2 ta harf yoki kino kodini kiriting.")
        return
    if not await pass_gate(message.chat.id, message.from_user.id):
        return
    results = search_content(text, limit=40)
    if not results:
        await message.answer(
            f"❌ <b>«{escape(text)}»</b> bo'yicha kino yoki serial topilmadi.\n\n"
            "Boshqa nom bilan urinib ko'ring yoki «🎬 Kino buyurtma berish» tugmasidan foydalaning.",
            parse_mode="HTML"
        )
        return
    SEARCH_CACHE[message.from_user.id] = (text, results)
    total = len(results)
    items = results[:LIST_PAGE_SIZE]
    kb = _content_list_markup(items, 0, total, LIST_PAGE_SIZE, "srch")
    await message.answer(
        f"🔍 <b>«{escape(text)}»</b> bo'yicha topildi: <b>{total}</b> ta\n\nKeraklisini tanlang:",
        parse_mode="HTML",
        reply_markup=kb
    )


# ============ BLOKLANGANLARNI KUZATISH ============
@dp.my_chat_member()
async def track_block_status(event: ChatMemberUpdated):
    if event.chat.type != "private":
        return
    new_status = event.new_chat_member.status
    if new_status == "kicked":
        remove_user(event.chat.id)
    elif new_status == "member":
        add_user(event.chat.id)


async def ad_reminder_loop():
    """Majburiy reklamaga 24 soat bo'lsa, adminlarga bir marta eslatma yuboradi."""
    while True:
        try:
            ad = get_ad()
            if ad and ad["version"] not in AD_REMINDED and time.time() - ad["updated_at"] >= AD_REFRESH_SECONDS:
                AD_REMINDED.add(ad["version"])
                for admin_id in ADMIN_IDS:
                    try:
                        await bot.send_message(
                            admin_id,
                            f"⏰ Majburiy reklamaga {AD_REFRESH_SECONDS // 3600} soat bo'ldi. Yangi reklama havolasini qo'yish vaqti!\n\n"
                            "«📣 Kirish reklamasi» tugmasini bosing."
                        )
                    except Exception:
                        pass
        except Exception as e:
            print(f"Reklama eslatmasida xato: {e}")
        await asyncio.sleep(300)


async def premium_reminder_loop():
    """Premium muddati tugashidan oldin foydalanuvchilarga bir marta eslatma yuboradi."""
    while True:
        try:
            for item in get_expiring_premium_users(PREMIUM_REMIND_SECONDS):
                user_id = item["user_id"]
                expires_at = item["expires_at"]
                tier = item["tier"]
                hours_left = max(1, (expires_at - int(time.time())) // 3600)
                try:
                    await bot.send_message(
                        user_id,
                        f"⏳ <b>Premium obunangiz tugashiga ~{hours_left} soat qoldi!</b>\n\n"
                        f"💎 Tarif: <b>{tier_label(tier)}</b>\n"
                        f"📅 Tugash vaqti: <b>{fmt_time(expires_at)}</b>\n\n"
                        "Uzluksiz tomosha qilish uchun obunani uzaytirishingiz mumkin 👇",
                        parse_mode="HTML",
                        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text="💎 Premiumni uzaytirish", callback_data="buy_premium")]
                        ])
                    )
                except Exception:
                    pass
                mark_premium_reminded(user_id, expires_at)
        except Exception as e:
            print(f"Premium eslatmasida xato: {e}")
        await asyncio.sleep(1800)


async def announce_movie_photo(code: str) -> str:
    """Tez import qilingan kinoni barcha e'lon kanallariga poster (yoki matn) bilan yuboradi."""
    item = get_movie(code)
    if not item:
        return "❌ Kino topilmadi."
    caption = announce_caption(item, code)
    kb = _announce_post_keyboard("movie", code, item, include_trailer=True, for_channel=True)
    poster_id = item.get("poster_file_id")
    if poster_id:
        sent, errors = await _broadcast_announcement(
            lambda cid: bot.send_photo(
                chat_id=cid, photo=poster_id,
                caption=caption, parse_mode="HTML", reply_markup=kb,
            )
        )
        return _format_announce_report("Rasm", sent, errors)
    sent, errors = await _broadcast_announcement(
        lambda cid: bot.send_message(
            chat_id=cid, text=caption,
            parse_mode="HTML", reply_markup=kb,
        )
    )
    return _format_announce_report("E'lon", sent, errors)


async def announce_custom_movie_post(code: str, custom_caption: str) -> str:
    """AI yaratgan tayyor viral postni barcha e'lon kanallariga poster bilan yuboradi."""
    item = get_movie(code)
    if not item:
        return "❌ Kino topilmadi."
    caption = append_movie_footer(escape(custom_caption or ""), code, BOT_USERNAME, max_len=1024)
    kb = _announce_post_keyboard("movie", code, item, include_trailer=True, for_channel=True)
    poster_id = item.get("poster_file_id")
    if poster_id:
        sent, errors = await _broadcast_announcement(
            lambda cid: bot.send_photo(
                chat_id=cid, photo=poster_id,
                caption=caption, parse_mode="HTML", reply_markup=kb,
            )
        )
        return _format_announce_report("AI post", sent, errors)
    sent, errors = await _broadcast_announcement(
        lambda cid: bot.send_message(
            chat_id=cid, text=caption,
            parse_mode="HTML", reply_markup=kb,
        )
    )
    return _format_announce_report("AI post", sent, errors)


_DAILY_DIGEST_LOCK = asyncio.Lock()


async def send_daily_digest(preview_chat_id: int | None = None, force: bool = False) -> dict:
    """Gemini orqali bugungi kun ma'lumoti va kinotavsiyani tayyorlab, kanal + barcha obunachilarga yuboradi."""
    async with _DAILY_DIGEST_LOCK:
        now = uz_now()
        day_key = now.strftime("%Y-%m-%d")
        if not preview_chat_id and not force and has_daily_digest_sent(day_key):
            return {"ok": False, "error": "Bugungi tavsiya allaqachon yuborilgan."}

        catalog = get_catalog_snapshot(limit=120)
        if not catalog:
            return {"ok": False, "error": "Katalog bo'sh — tavsiya qilinadigan kino yo'q."}

        recent_codes = get_recent_digest_codes(days=14)
        digest = await asyncio.to_thread(
            generate_daily_recommendation,
            catalog,
            now,
            recent_codes,
            None,
            None,
            DAILY_DIGEST_USE_SEARCH,
        )
        if not digest:
            return {"ok": False, "error": "Gemini javob bermadi (GEMINI_API_KEY ni tekshiring)."}

        code = str(digest["code"])
        item = get_movie(code)
        kind = "movie"
        if not item:
            item = get_series(code)
            kind = "series"
        if not item:
            return {"ok": False, "error": f"Tanlangan kod ({code}) bazadan topilmadi."}

        caption = build_daily_digest_html(
            digest, item, code, kind=kind, bot_username=BOT_USERNAME, max_len=1024
        )
        kb = _announce_post_keyboard(kind, code, item, include_trailer=True, for_channel=True)
        poster_id = item.get("poster_file_id")

        async def _send_to(chat_id: int):
            if poster_id:
                await bot.send_photo(
                    chat_id=chat_id,
                    photo=poster_id,
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            else:
                await bot.send_message(
                    chat_id=chat_id,
                    text=caption,
                    parse_mode="HTML",
                    reply_markup=kb,
                )

        if preview_chat_id is not None:
            try:
                await _send_to(preview_chat_id)
            except Exception as e:
                return {"ok": False, "error": str(e)[:180]}
            return {
                "ok": True,
                "code": code,
                "is_special_day": digest["is_special_day"],
                "used_search": digest.get("used_search", False),
            }

        # 1) Barcha e'lon kanallariga
        sent_channels, ch_errors = await _broadcast_announcement(_send_to)
        if ch_errors == ["NO_CHANNELS"]:
            ch_errors = []

        # 2) Botdagi BARCHA foydalanuvchilarga
        users = get_all_users()
        sent_users = 0
        failed_users = 0
        for uid in users:
            for attempt in range(2):
                try:
                    await _send_to(uid)
                    sent_users += 1
                    break
                except TelegramRetryAfter as e:
                    if attempt == 0:
                        await asyncio.sleep(min(float(e.retry_after) + 0.5, 15.0))
                        continue
                    failed_users += 1
                except TelegramForbiddenError:
                    failed_users += 1
                    remove_user(uid)
                    break
                except Exception:
                    failed_users += 1
                    break
            await asyncio.sleep(0.05)

        record_daily_digest(
            day_key=day_key,
            code=code,
            is_special=digest["is_special_day"],
            sent_users=sent_users,
            failed_users=failed_users,
            sent_channels=sent_channels,
        )

        kind_note = "🎉 Maxsus kun + kinotavsiya" if digest["is_special_day"] else "🎬 Oddiy kun — faqat kinotavsiya"
        err_note = ("\n\nKanal xatolari:\n" + "\n".join(ch_errors)) if ch_errors else ""
        summary = (
            "🌅 <b>Kunlik AI tavsiya yuborildi!</b>\n\n"
            f"Tur: {kind_note}\n"
            f"Kod: <code>{escape(code)}</code>\n"
            f"👤 Obunachilar: <b>{sent_users}</b> yuborildi, <b>{failed_users}</b> xato\n"
            f"📡 Kanallar: <b>{sent_channels}</b> ta{err_note}"
        )
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(admin_id, summary, parse_mode="HTML")
            except Exception:
                pass

        return {
            "ok": True,
            "code": code,
            "is_special_day": digest["is_special_day"],
            "used_search": digest.get("used_search", False),
            "sent_users": sent_users,
            "failed_users": failed_users,
            "sent_channels": sent_channels,
            "channel_errors": ch_errors,
        }


async def daily_digest_loop():
    """Har kuni ertalab belgilangan soatda (standart 08:00 Toshkent) kunlik tavsiyani yuboradi."""
    while True:
        try:
            now = uz_now()
            day_key = now.strftime("%Y-%m-%d")
            if (
                is_daily_digest_enabled(DAILY_DIGEST_ENABLED)
                and is_in_digest_window(now, DAILY_DIGEST_HOUR, DAILY_DIGEST_MINUTE, window_minutes=120)
                and not has_daily_digest_sent(day_key)
            ):
                res = await send_daily_digest()
                if not res.get("ok"):
                    print(f"Kunlik AI tavsiya yuborilmadi: {res.get('error')}")
                    # API xato bo'lsa, bir daqiqa spam qilmaslik uchun 15 daqiqa kutamiz
                    await asyncio.sleep(900)
                    continue
        except Exception as e:
            print(f"Kunlik tavsiya loop xatosi: {e}")
        await asyncio.sleep(30)


def _register_runtime_hooks():
    hooks.pass_gate = pass_gate
    hooks.check_subscription = check_subscription
    hooks.get_missing_sponsors = get_missing_sponsors
    hooks.can_access = can_access
    hooks.can_forward = can_forward
    hooks.deliver_content = deliver_content_private
    hooks.send_premium_offer = send_premium_offer
    hooks.begin_feedback = begin_feedback
    hooks.begin_premium_order = begin_premium_order
    hooks.tier_label = tier_label
    hooks.fmt_time = fmt_time
    hooks.fmt_price = fmt_price
    hooks.announce_movie_photo = announce_movie_photo
    hooks.announce_custom_movie_post = announce_custom_movie_post
    hooks.send_daily_digest = send_daily_digest


_register_runtime_hooks()


async def main():
    global BOT_USERNAME
    init_db()
    me = await bot.get_me()
    BOT_USERNAME = me.username
    hooks.bot_username = BOT_USERNAME
    print(f"Bot ishga tushdi... @{BOT_USERNAME}")
    if WEBAPP_URL.startswith("https://"):
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="📱 Ilova", web_app=WebAppInfo(url=f"{WEBAPP_URL}/app"))
            )
        except Exception as e:
            print(f"Menu button o'rnatilmadi: {e}")
    else:
        print(
            "⚠️ WEBAPP_URL https:// bilan boshlanmagani uchun Telegramda Mini App tugmalari chiqmaydi! "
            "(.env da WEBAPP_URL=https://... yozing)"
        )
    webapp_runner = await start_webapp_runner(
        bot=bot,
        bot_username=BOT_USERNAME,
        host=WEBAPP_HOST,
        port=WEBAPP_PORT,
        demo_user_id=WEBAPP_DEMO_USER_ID,
    )
    asyncio.create_task(ad_reminder_loop())
    asyncio.create_task(premium_reminder_loop())
    asyncio.create_task(daily_digest_loop())
    try:
        await dp.start_polling(bot)
    finally:
        await webapp_runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
