"""UZFILM AI-Rejim handlerlari:
- 🧠 AI Kino-Maslahatchi + «Nomini eslolmayapman!» (erkin matn)
- 📸 Kadr / Skrinshot / Poster bo'yicha kino topish (Gemini Vision)
- 🎙 Ovozli AI qidiruv (Gemini Audio)
- 🎭 Spoylersiz AI kino tahlili (kino/serial kartochkasida)
- 📢 Admin: AI Viral Post & Instagram Reels ssenariy generatori
"""

import asyncio
import io
import time
from html import escape

from aiogram import Bot, Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import (
    ADMIN_IDS,
    FREE_DAILY_AI_LIMIT,
    PREMIUM_DAILY_AI_LIMIT,
)
from db import (
    consume_daily_limit,
    get_catalog_snapshot,
    get_daily_usage,
    get_movie,
    get_premium_tier,
    get_series,
    search_content,
)
from keyboards.modern import (
    BTN_MENU_CATALOG,
    BTN_MENU_HOME,
    BTN_MENU_PREMIUM,
    BTN_MENU_PROFILE,
    BTN_MENU_SEARCH,
)
from services.ai_assistant import (
    analyze_movie_spoiler_free,
    format_analysis_html,
    generate_viral_post,
    identify_movie_from_image,
    is_ai_configured,
    recommend_from_query,
    recommend_from_voice,
)
from services.hooks import hooks
from services.ui import edit_or_send

router = Router(name="ai_mode")

_MAX_MEDIA_BYTES = 12 * 1024 * 1024  # 12 MB xavfsiz chegara
_MAX_VOICE_SECONDS = 60

# Spoylersiz tahlillar uchun xotiradagi kesh (takroriy bosishda token sarflamaydi)
_ANALYSIS_CACHE: dict[tuple[str, str], dict] = {}
# Admin AI post qoralamalari (kanalga yuborish uchun)
_AI_POST_CACHE: dict[str, dict] = {}

_EXIT_BUTTONS = {
    BTN_MENU_HOME,
    BTN_MENU_CATALOG,
    BTN_MENU_SEARCH,
    BTN_MENU_PROFILE,
    BTN_MENU_PREMIUM,
}

_QUICK_PROMPTS = {
    "funny": "Bugun kechqurun do'stlar bilan kuladigan zo'r komediya tavsiya qil.",
    "family": "Ota-ona va oila bilan birga ko'rishga mos, 18+ sahnalarsiz yaxshi kino tavsiya qil.",
    "twist": "Oxiri kutilmagan, miyani ishlatadigan zo'r triller yoki fantastika tavsiya qil.",
    "pair": "Men jangari xohlayman, do'stim esa komediya va sarguzasht. Ikkalamizga ham yoqadigan bitta kino ber.",
}


class AiMode(StatesGroup):
    active = State()


def _is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def _ai_limit_for_user(user_id: int) -> tuple[int | None, bool]:
    """(kunlik_limit_yoki_None_cheksiz, is_premium) qaytaradi."""
    if _is_admin(user_id):
        return None, True
    if get_premium_tier(user_id) >= 1:
        return PREMIUM_DAILY_AI_LIMIT, True
    return FREE_DAILY_AI_LIMIT, False


def _has_ai_quota(user_id: int) -> tuple[bool, int, int | None, bool]:
    """(ruxsat_bor, ishlatilgan, limit_yoki_None, is_premium) qaytaradi (limitni hali sarflamaydi)."""
    limit, is_prem = _ai_limit_for_user(user_id)
    if limit is None:
        return True, 0, None, True
    used = get_daily_usage(user_id, "ai")
    return used < limit, used, limit, is_prem


def _consume_ai_quota(user_id: int) -> tuple[int, int | None]:
    limit, _ = _ai_limit_for_user(user_id)
    if limit is None:
        return 0, None
    _, used = consume_daily_limit(user_id, "ai", limit)
    return used, limit


def _quota_badge(user_id: int) -> str:
    _, used, limit, is_prem = _has_ai_quota(user_id)
    if _is_admin(user_id):
        return "👑 Admin: cheksiz"
    left = max(0, (limit or 0) - used)
    tier_tag = "💎 Premium" if is_prem else "🆓 Oddiy"
    return f"{tier_tag} • Bugungi AI limit: <b>{left}/{limit}</b>"


def _limit_reached_text(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    limit, is_prem = _ai_limit_for_user(user_id)
    if is_prem:
        text = (
            f"⏳ Bugungi AI limitingiz tugadi (<b>{limit}/{limit}</b>).\n\n"
            "Ertaga limit yana yangilanadi! Hozircha oddiy qidiruv va katalogdan foydalanishingiz mumkin."
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎬 Katalog", callback_data="cat_menu")],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ])
    else:
        text = (
            f"⏳ Bugungi bepul AI limitingiz tugadi (<b>{limit}/{limit}</b>).\n\n"
            f"💎 <b>Premium</b> bilan kuniga <b>{PREMIUM_DAILY_AI_LIMIT} ta</b> AI so'rov "
            "(kadrdan topish, ovozli qidiruv, maslahatchi) ochiladi!"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💎 Premium olish", callback_data="buy_premium")],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ])
    return text, kb


def _ai_menu_text(user_id: int) -> str:
    cfg_note = "" if is_ai_configured() else "\n\n⚠️ <i>AI kaliti (GEMINI_API_KEY) hali ulanmagan.</i>"
    return (
        "🤖✨ <b>UZFILM AI-Rejim</b>\n\n"
        "Menga istalgancha yozing, <b>rasm</b> yoki <b>ovozli xabar</b> yuboring:\n\n"
        "• 💬 <b>Erkin maslahat:</b> <i>«Do'stlar bilan kuladigan 2020+ kino ber»</i>\n"
        "• 🕵️ <b>Syujetdan topish:</b> <i>«Bir odam tush ichiga kirib sir o'g'irlaydi»</i>\n"
        "• 👥 <b>2 kishiga kino:</b> <i>«Men jangari, u romantika xohlaydi»</i>\n"
        "• 📸 <b>Kadr / Skrinshot:</b> TikTok/Reels’dan rasm tashlang — kinosini topaman!\n"
        "• 🎙 <b>Ovozli xabar:</b> Gapirib yuboring — o'zim tushunib kino tanlayman!\n\n"
        f"{_quota_badge(user_id)}"
        f"{cfg_note}"
    )


def _ai_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="😂 Kulgili kino", callback_data="ai_q:funny"),
            InlineKeyboardButton(text="👨‍👩‍👧 Oila bilan", callback_data="ai_q:family"),
        ],
        [
            InlineKeyboardButton(text="🤯 Oxiri kutilmagan", callback_data="ai_q:twist"),
            InlineKeyboardButton(text="👥 2 kishiga kino", callback_data="ai_q:pair"),
        ],
        [
            InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="ai_exit"),
        ],
    ])


def _get_item(code: str) -> tuple[str, dict] | tuple[None, None]:
    m = get_movie(code)
    if m:
        return "movie", m
    s = get_series(code)
    if s:
        return "series", s
    return None, None


def _build_rec_response(
    user_id: int,
    ai_res: dict,
    transcript: str | None = None,
) -> tuple[str, InlineKeyboardMarkup]:
    lines: list[str] = []
    if transcript:
        lines.append(f"🎙 <i>«{escape(transcript)}»</i>\n")
    if ai_res.get("reply"):
        lines.append(f"🤖 {escape(ai_res['reply'])}")

    rows: list[list[InlineKeyboardButton]] = []
    picked_codes: set[str] = set()
    rec_items_text: list[str] = []

    for rec in ai_res.get("recommendations") or []:
        code = str(rec["code"])
        kind, item = _get_item(code)
        if not item:
            continue
        picked_codes.add(code)
        icon = "🎬" if kind == "movie" else "📺"
        lock = " 🔒" if item.get("premium_level", 0) > 0 else ""
        title = item.get("title") or f"#{code}"
        yr = f" ({item['year']})" if item.get("year") else ""
        reason = rec.get("reason") or ""
        rec_items_text.append(f"\n{icon} <b>{escape(title)}</b>{yr}{lock} [<code>{escape(code)}</code>]" + (f"\n   └ <i>{escape(reason)}</i>" if reason else ""))
        rows.append([InlineKeyboardButton(text=f"▶️ {title}{yr} [{code}]"[:60], callback_data=f"pick:{code}")])

    # Agar AI syujetdan nom topgan bo'lsa — snapshotga kirmagan kinolarni ham DB dan qidiramiz
    detected = ai_res.get("detected_titles") or []
    extra_found = []
    if detected:
        for t in detected:
            for match in search_content(t, limit=2):
                if match["code"] not in picked_codes:
                    picked_codes.add(match["code"])
                    extra_found.append(match)
        if not rec_items_text and detected:
            lines.append("\n🔎 <b>Aniqlangan nomlar:</b> " + ", ".join(escape(t) for t in detected[:3]))
        for item in extra_found[:3]:
            icon = "🎬" if item["kind"] == "movie" else "📺"
            lock = " 🔒" if item.get("premium_level", 0) > 0 else ""
            yr = f" ({item['year']})" if item.get("year") else ""
            rec_items_text.append(f"\n{icon} <b>{escape(item['title'])}</b>{yr}{lock} [<code>{escape(item['code'])}</code>]")
            rows.append([InlineKeyboardButton(
                text=f"▶️ {item['title']}{yr} [{item['code']}]"[:60],
                callback_data=f"pick:{item['code']}",
            )])

    if rec_items_text:
        lines.append("".join(rec_items_text))
    elif ai_res.get("suggest_order") or detected:
        lines.append("\n📭 <i>Bu kino hozircha bazamizda topilmadi — buyurtma berishingiz mumkin!</i>")
        rows.append([InlineKeyboardButton(text="🎬 Kino buyurtma berish", callback_data="w_feedback")])

    used, limit = _consume_ai_quota(user_id)
    if limit is not None:
        lines.append(f"\n\n📊 Bugungi AI limit: <b>{max(0, limit - used)}/{limit}</b>")

    rows.append([
        InlineKeyboardButton(text="🔄 Yana so'rash", callback_data="ai_menu"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="ai_exit"),
    ])
    return "\n".join(lines)[:4000], InlineKeyboardMarkup(inline_keyboard=rows)


async def _handle_text_query(target_msg: Message, user_id: int, query: str):
    if not is_ai_configured():
        await target_msg.answer(
            "⚠️ AI-Rejim hozircha sozlanmagan (<code>GEMINI_API_KEY</code> qo'shilmagan).\n"
            "Oddiy qidiruv uchun kino nomi yoki kodini yozishingiz mumkin.",
            parse_mode="HTML",
        )
        return
    allowed, _, _, _ = _has_ai_quota(user_id)
    if not allowed:
        text, kb = _limit_reached_text(user_id)
        await target_msg.answer(text, parse_mode="HTML", reply_markup=kb)
        return

    wait_msg = await target_msg.answer("🧠 <b>AI o'ylamoqda...</b>", parse_mode="HTML")
    catalog = get_catalog_snapshot(limit=100)
    res = await asyncio.to_thread(recommend_from_query, query, catalog)
    if not res:
        await wait_msg.edit_text(
            "⚠️ AI hozir javob berolmadi. Bir ozdan keyin qayta urinib ko'ring yoki oddiy qidiruvdan foydalaning."
        )
        return
    text, kb = _build_rec_response(user_id, res)
    await wait_msg.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.message(Command("ai"), F.chat.type == "private")
async def ai_command(message: Message, state: FSMContext):
    uid = message.from_user.id
    if hooks.pass_gate and not await hooks.pass_gate(message.chat.id, uid):
        return
    await state.set_state(AiMode.active)
    await message.answer(_ai_menu_text(uid), parse_mode="HTML", reply_markup=_ai_menu_keyboard())


@router.callback_query(F.data == "ai_menu")
async def ai_menu_callback(callback: CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if hooks.pass_gate and not await hooks.pass_gate(callback.message.chat.id, uid):
        await callback.answer()
        return
    await state.set_state(AiMode.active)
    await edit_or_send(callback, _ai_menu_text(uid), _ai_menu_keyboard())


@router.callback_query(F.data == "ai_exit")
async def ai_exit_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    from keyboards.modern import dashboard_keyboard
    from services.ui import dashboard_text
    uid = callback.from_user.id
    await edit_or_send(callback, dashboard_text(uid), dashboard_keyboard(uid))


@router.callback_query(F.data.startswith("ai_q:"))
async def ai_quick_prompt(callback: CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    key = callback.data.split(":", 1)[1]
    prompt = _QUICK_PROMPTS.get(key)
    if not prompt:
        await callback.answer()
        return
    await state.set_state(AiMode.active)
    await callback.answer("🤖 AI qidirmoqda...")
    await _handle_text_query(callback.message, uid, prompt)


@router.message(AiMode.active, F.photo)
async def ai_photo_identify(message: Message, state: FSMContext):
    uid = message.from_user.id
    if not is_ai_configured():
        await message.answer("⚠️ AI kadr aniqlash uchun <code>GEMINI_API_KEY</code> ulanmagan.", parse_mode="HTML")
        return
    allowed, _, _, _ = _has_ai_quota(uid)
    if not allowed:
        text, kb = _limit_reached_text(uid)
        await message.answer(text, parse_mode="HTML", reply_markup=kb)
        return

    photo = message.photo[-1]
    if photo.file_size and photo.file_size > _MAX_MEDIA_BYTES:
        await message.answer("⚠️ Rasm juda katta (maks. 12 MB). Kichikroq skrinshot yuboring.")
        return

    wait_msg = await message.answer("📸 <b>Kadr tahlil qilinmoqda...</b>", parse_mode="HTML")
    try:
        buf = io.BytesIO()
        await message.bot.download(photo.file_id, destination=buf)
        img_bytes = buf.getvalue()
    except Exception:
        await wait_msg.edit_text("⚠️ Rasmni yuklab bo'lmadi. Qayta yuboring.")
        return

    res = await asyncio.to_thread(
        identify_movie_from_image,
        img_bytes,
        "image/jpeg",
        message.caption or "",
    )
    if not res:
        await wait_msg.edit_text("⚠️ AI bu rasmni tahlil qila olmadi. Keyinroq qayta urinib ko'ring.")
        return

    used, limit = _consume_ai_quota(uid)
    quota_tail = f"\n\n📊 Bugungi AI limit: <b>{max(0, limit - used)}/{limit}</b>" if limit is not None else ""

    if not res["found"] or (not res["title_en"] and not res["title_uz"]):
        await wait_msg.edit_text(
            "🤔 Bu rasmdan aniq kino yoki serialni taniy olmadim.\n"
            "Boshqa aniqroq kadr yoki qisqa izoh bilan yuborib ko'ring." + quota_tail,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="ai_exit")],
            ]),
        )
        return

    title_display = res["title_uz"] or res["title_en"]
    if res["title_uz"] and res["title_en"] and res["title_uz"].casefold() != res["title_en"].casefold():
        title_display = f"{res['title_uz']} ({res['title_en']})"
    yr_str = f" ({res['year']})" if res.get("year") else ""

    found_items = []
    seen_codes: set[str] = set()
    for q in (res["title_en"], res["title_uz"]):
        if not q:
            continue
        for match in search_content(q, limit=3):
            if match["code"] not in seen_codes:
                seen_codes.add(match["code"])
                found_items.append(match)

    lines = [
        f"📸 <b>AI aniqladi:</b> {escape(title_display)}{yr_str}",
    ]
    if res.get("confidence"):
        lines.append(f"🎯 Ishonch: <i>{escape(res['confidence'])}</i>")
    if res.get("summary"):
        lines.append(f"📝 {escape(res['summary'])}")

    rows: list[list[InlineKeyboardButton]] = []
    if found_items:
        lines.append("\n✅ <b>Bazamizda topildi:</b>")
        for item in found_items[:4]:
            icon = "🎬" if item["kind"] == "movie" else "📺"
            lock = " 🔒" if item.get("premium_level", 0) > 0 else ""
            iyr = f" ({item['year']})" if item.get("year") else ""
            rows.append([InlineKeyboardButton(
                text=f"▶️ {icon}{lock} {item['title']}{iyr} [{item['code']}]"[:60],
                callback_data=f"pick:{item['code']}",
            )])
    else:
        lines.append("\n📭 <i>Bu kino hozircha bazamizda yo'q — buyurtma berishingiz mumkin!</i>")
        rows.append([InlineKeyboardButton(text="🎬 Kino buyurtma berish", callback_data="w_feedback")])

    rows.append([
        InlineKeyboardButton(text="🔄 Yana so'rash", callback_data="ai_menu"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="ai_exit"),
    ])
    await wait_msg.edit_text("\n".join(lines) + quota_tail, parse_mode="HTML",
                             reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(AiMode.active, F.voice)
async def ai_voice_search(message: Message, state: FSMContext):
    uid = message.from_user.id
    if not is_ai_configured():
        await message.answer("⚠️ Ovozli AI qidiruv uchun <code>GEMINI_API_KEY</code> ulanmagan.", parse_mode="HTML")
        return
    allowed, _, _, _ = _has_ai_quota(uid)
    if not allowed:
        text, kb = _limit_reached_text(uid)
        await message.answer(text, parse_mode="HTML", reply_markup=kb)
        return

    voice = message.voice
    if voice.duration and voice.duration > _MAX_VOICE_SECONDS:
        await message.answer(f"⚠️ Ovozli xabar juda uzun (maks. {_MAX_VOICE_SECONDS} soniya). Qisqaroq gapirib yuboring.")
        return
    if voice.file_size and voice.file_size > _MAX_MEDIA_BYTES:
        await message.answer("⚠️ Ovozli fayl juda katta.")
        return

    wait_msg = await message.answer("🎙 <b>Ovozli xabar tinglanmoqda...</b>", parse_mode="HTML")
    try:
        buf = io.BytesIO()
        await message.bot.download(voice.file_id, destination=buf)
        audio_bytes = buf.getvalue()
    except Exception:
        await wait_msg.edit_text("⚠️ Ovozli xabarni yuklab bo'lmadi.")
        return

    catalog = get_catalog_snapshot(limit=100)
    res = await asyncio.to_thread(
        recommend_from_voice,
        audio_bytes,
        catalog,
        voice.mime_type or "audio/ogg",
    )
    if not res:
        await wait_msg.edit_text("⚠️ Ovozli xabarni tushunib bo'lmadi. Yana bir bor yuborib ko'ring.")
        return

    text, kb = _build_rec_response(uid, res, transcript=res.get("transcript"))
    await wait_msg.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.message(AiMode.active, F.text)
async def ai_text_query(message: Message, state: FSMContext):
    txt = (message.text or "").strip()
    if not txt:
        return
    if txt.startswith("/start") or txt.startswith("/restart"):
        await state.clear()
        from keyboards.modern import dashboard_keyboard
        from services.ui import dashboard_text
        await message.answer(
            dashboard_text(message.from_user.id),
            parse_mode="HTML",
            reply_markup=dashboard_keyboard(message.from_user.id),
        )
        return
    if txt in _EXIT_BUTTONS:
        await state.clear()
        if txt == BTN_MENU_HOME:
            from keyboards.modern import dashboard_keyboard
            from services.ui import dashboard_text
            await message.answer(
                dashboard_text(message.from_user.id),
                parse_mode="HTML",
                reply_markup=dashboard_keyboard(message.from_user.id),
            )
            return
        await message.answer("🔄 AI-Rejimdan chiqildi. Tugmani yana bir marta bosing.")
        return
    if txt.isdigit():
        await state.clear()
        if hooks.deliver_content:
            await hooks.deliver_content(message.chat.id, txt, message.from_user.id)
        return
    if len(txt) < 2:
        await message.answer("💬 Kamida 2 ta harf yozing, yoki rasm/ovozli xabar yuboring.")
        return
    await _handle_text_query(message, message.from_user.id, txt)


# ============ KINO/SERIAL KARTOCHKASIDA SPOYLERSIZ AI TAHLIL ============
@router.callback_query(F.data.startswith("ai_info:"))
async def ai_movie_analysis_callback(callback: CallbackQuery):
    parts = callback.data.split(":", 2)
    if len(parts) != 3:
        await callback.answer()
        return
    _, kind, code = parts
    item = get_movie(code) if kind == "movie" else get_series(code)
    if not item:
        await callback.answer("❌ Topilmadi.", show_alert=True)
        return
    if not is_ai_configured():
        await callback.answer("ℹ️ AI tahlil uchun GEMINI_API_KEY ulanmagan.", show_alert=True)
        return

    cache_key = (kind, code)
    cached = _ANALYSIS_CACHE.get(cache_key)
    if cached:
        await callback.answer("🤖 AI tahlil tayyor!")
        await callback.message.answer(
            format_analysis_html(item.get("title") or f"#{code}", cached),
            parse_mode="HTML",
        )
        return

    uid = callback.from_user.id
    allowed, _, _, _ = _has_ai_quota(uid)
    if not allowed:
        text, kb = _limit_reached_text(uid)
        await callback.answer()
        await callback.message.answer(text, parse_mode="HTML", reply_markup=kb)
        return

    await callback.answer("🤖 AI tahlil tayyorlanmoqda...")
    analysis = await asyncio.to_thread(analyze_movie_spoiler_free, item)
    if not analysis:
        await callback.message.answer("⚠️ AI tahlilni tayyorlab bo'lmadi. Keyinroq qayta urinib ko'ring.")
        return

    _ANALYSIS_CACHE[cache_key] = analysis
    _consume_ai_quota(uid)
    await callback.message.answer(
        format_analysis_html(item.get("title") or f"#{code}", analysis),
        parse_mode="HTML",
    )


# ============ ADMIN: AI VIRAL POST & REELS SSENARIY GENERATOR ============
@router.callback_query(F.data.startswith("ai_post:"))
async def ai_viral_post_callback(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    code = callback.data.split(":", 1)[1]
    movie = get_movie(code)
    if not movie:
        # Tez Import qoralamasi hali saqlanmagan bo'lishi mumkin
        from handlers.quick_import import QUICK_DRAFTS
        draft = next((d for d in QUICK_DRAFTS.values() if d.get("code") == code), None)
        if draft:
            movie = {
                "title": (draft.get("meta") or {}).get("title") or draft.get("detected_title") or f"#{code}",
                "year": (draft.get("meta") or {}).get("year"),
                "genres": (draft.get("meta") or {}).get("genres"),
                "rating_imdb": (draft.get("meta") or {}).get("rating_imdb"),
                "info": draft.get("info") or draft.get("base_info") or "",
            }
    if not movie:
        await callback.answer("❌ Kino topilmadi.", show_alert=True)
        return
    if not is_ai_configured():
        await callback.answer("ℹ️ GEMINI_API_KEY ulanmagan.", show_alert=True)
        return

    await callback.answer("✨ Viral post yozilmoqda...")
    wait_msg = await callback.message.answer("✨ <b>AI viral post va Reels ssenariy tayyorlamoqda...</b>", parse_mode="HTML")
    res = await asyncio.to_thread(generate_viral_post, movie, code, hooks.bot_username)
    if not res:
        await wait_msg.edit_text("⚠️ AI post yaratib bo'lmadi. Qayta urinib ko'ring.")
        return

    _AI_POST_CACHE[code] = res
    full_post = res["post_text"]
    if res.get("hashtags"):
        full_post += f"\n\n{res['hashtags']}"

    text = (
        f"📢 <b>Telegram kanal posti (#{escape(code)}):</b>\n"
        f"<pre>{escape(full_post)}</pre>\n\n"
        f"🎥 <b>20 soniyalik Reels / Shorts ssenariy:</b>\n"
        f"{escape(res['reels_script'])}"
    )
    rows = []
    if get_movie(code):
        rows.append([InlineKeyboardButton(text="🚀 Shu postni kanalga e'lon qilish", callback_data=f"ai_post_pub:{code}")])
    rows.append([InlineKeyboardButton(text="🔄 Qayta yozish", callback_data=f"ai_post:{code}")])
    await wait_msg.edit_text(text[:4000], parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("ai_post_pub:"))
async def ai_viral_post_publish(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    code = callback.data.split(":", 1)[1]
    cached = _AI_POST_CACHE.get(code)
    if not cached:
        await callback.answer("⏱ Avval «✨ AI Post» tugmasi bilan post yarating.", show_alert=True)
        return
    movie = get_movie(code)
    if not movie:
        await callback.answer("❌ Kino topilmadi.", show_alert=True)
        return

    caption = cached["post_text"]
    if cached.get("hashtags"):
        caption += f"\n\n{cached['hashtags']}"

    await callback.answer("📤 Kanalga yuborilmoqda...")
    if hooks.announce_custom_movie_post:
        report = await hooks.announce_custom_movie_post(code, caption)
    else:
        report = "⚠️ E'lon funksiyasi ulanmagan."
    await callback.message.answer(report, parse_mode="HTML")
