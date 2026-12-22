"""1-bosqich zamonaviy UX, filtr, tarix, baholash, tavsiya va bildirishnoma handlerlari."""

import re
from html import escape
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import default_state
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile

from config import CHANNEL_1, CHANNEL_2, LIST_PAGE_SIZE, TOKEN_EMOJI
from db import (
    get_movie,
    get_series,
    get_episodes,
    get_watch_history,
    filter_content,
    get_similar_content,
    get_mood_recommendations,
    set_rating,
    toggle_content_subscription,
    add_xp,
    toggle_episode_reaction,
    list_announce_channels,
)
from keyboards.modern import (
    BTN_MENU_HOME,
    BTN_MENU_CATALOG,
    BTN_MENU_SEARCH,
    BTN_MENU_PROFILE,
    dashboard_keyboard,
    movie_keyboard,
    seasons_keyboard,
    episodes_keyboard,
    episode_player_keyboard,
    rating_keyboard,
    filter_keyboard,
)
from services.hooks import hooks
from services.metadata import GENRE_CHOICES, YEAR_CHOICES, LANG_CHOICES
from services.passport import generate_passport_png
from services.ui import dashboard_text, profile_text, edit_or_send

router = Router(name="modern")


async def _gate_ok(chat_id: int, user_id: int) -> bool:
    if hooks.pass_gate:
        return await hooks.pass_gate(chat_id, user_id)
    return True


@router.message(F.text == BTN_MENU_HOME, F.chat.type == "private", default_state)
async def home_menu_message(message: Message):
    uid = message.from_user.id
    if not await _gate_ok(message.chat.id, uid):
        return
    await message.answer(
        dashboard_text(uid),
        parse_mode="HTML",
        reply_markup=dashboard_keyboard(uid),
    )


@router.callback_query(F.data == "home_menu")
async def home_menu_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    if not await _gate_ok(callback.message.chat.id, uid):
        await callback.answer()
        return
    await edit_or_send(callback, dashboard_text(uid), dashboard_keyboard(uid))


# ============ KABINET (PROFIL) ============
def _profile_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📜 Ko'rish tarixi", callback_data="history:0"),
            InlineKeyboardButton(text="❤️ Sevimlilar", callback_data="fav_list:0"),
        ],
        [
            InlineKeyboardButton(text=f"{TOKEN_EMOJI} Hamyonim", callback_data="wallet_open"),
            InlineKeyboardButton(text="🎁 Tekin token", callback_data="w_free"),
        ],
        [
            InlineKeyboardButton(text="🎟 Promokod", callback_data="promo_enter"),
            InlineKeyboardButton(text="🎁 Do'stga sovg'a", callback_data="gift_menu"),
        ],
        [
            InlineKeyboardButton(text="🪪 Kinoman Pasporti", callback_data="passport_send"),
            InlineKeyboardButton(text="💎 Premium olish", callback_data="buy_premium"),
        ],
        [
            InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"),
        ],
    ])


@router.message(Command("profile"), F.chat.type == "private")
@router.message(F.text == BTN_MENU_PROFILE, F.chat.type == "private", default_state)
async def profile_message(message: Message):
    uid = message.from_user.id
    if not await _gate_ok(message.chat.id, uid):
        return
    await message.answer(
        profile_text(uid, message.from_user.full_name),
        parse_mode="HTML",
        reply_markup=_profile_keyboard(),
    )


@router.callback_query(F.data == "profile_open")
async def profile_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    if not await _gate_ok(callback.message.chat.id, uid):
        await callback.answer()
        return
    await edit_or_send(
        callback,
        profile_text(uid, callback.from_user.full_name),
        _profile_keyboard(),
    )


# ============ ALOQA VA BUYURTMA MENYUSI ============
@router.callback_query(F.data == "contact_menu")
async def contact_menu_callback(callback: CallbackQuery):
    if not await _gate_ok(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    rows = [
        [
            InlineKeyboardButton(text="⭐ Premium buyurtma", callback_data="w_porder"),
            InlineKeyboardButton(text="📨 Taklif / shikoyat", callback_data="w_feedback"),
        ],
    ]
    ch_row = []
    ann = list_announce_channels()
    if ann:
        for ch in ann[:2]:
            url = ch.get("url") or (f"https://t.me/{ch['username']}" if ch.get("username") else None)
            if url:
                ch_row.append(InlineKeyboardButton(text=f"📢 {ch['title']}"[:28], url=url))
    else:
        if CHANNEL_1:
            ch_row.append(InlineKeyboardButton(text="📂 Barcha kinolar kanali", url=f"https://t.me/{CHANNEL_1.lstrip('@')}"))
        if CHANNEL_2:
            ch_row.append(InlineKeyboardButton(text="🎬 Buyurtmalar kanali", url=f"https://t.me/{CHANNEL_2.lstrip('@')}"))
    if ch_row:
        rows.append(ch_row)
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    await edit_or_send(
        callback,
        "📨 <b>Aloqa va Kino Buyurtma</b>\n\n"
        "• ⭐ <b>Premium buyurtma</b> — kerakli kino/serialni adminga buyurtma qiling.\n"
        "• 📨 <b>Taklif / shikoyat</b> — fikr va savollaringizni yuboring.\n"
        "• 📢 Kanallarimiz orqali yangiliklarni kuzating.",
        kb,
    )


# ============ QIDIRISH TUGMASI (IXCHAM MENYUDAN) ============
@router.message(F.text == BTN_MENU_SEARCH, F.chat.type == "private", default_state)
async def compact_search_button(message: Message):
    if not await _gate_ok(message.chat.id, message.from_user.id):
        return
    await message.answer(
        "🔍 <b>Kino yoki serial qidirish</b>\n\n"
        "Kino nomini (masalan: <code>Avatar</code>) yoki kodini (<code>1001</code>) yozib yuboring.\n"
        "Yoki tezkor inline qidiruvdan foydalaning 👇",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⚡ Tezkor qidirish (@inline)", switch_inline_query_current_chat="")],
            [InlineKeyboardButton(text="🧠 Menga kino tanla", callback_data="mood_start")],
        ]),
    )


# ============ AQLLI KATALOG VA FILTR ============
def _filter_summary_text(total: int, kind: str, genre: str, year_bucket: str, lang: str, sort: str) -> str:
    kind_lbl = {"all": "Barchasi", "movie": "Kinolar", "series": "Seriallar"}[kind]
    sort_lbl = {"latest": "Yangi", "top": "Eng ko'p ko'rilgan", "rating": "Yuqori reyting"}[sort]
    genre_lbl = dict(GENRE_CHOICES).get(genre, genre)
    year_lbl = dict(YEAR_CHOICES).get(year_bucket, year_bucket)
    lang_lbl = dict(LANG_CHOICES).get(lang, lang)
    return (
        f"🎬 <b>Katalog va Aqlli Filtr</b> (topildi: <b>{total}</b> ta)\n\n"
        f"• Tur: <b>{kind_lbl}</b> | Saralash: <b>{sort_lbl}</b>\n"
        f"• {genre_lbl} | {year_lbl} | {lang_lbl}\n\n"
        "Filtrlarni o'zgartiring yoki pastdan tanlang 👇"
    )


async def _show_filtered_catalog(target, kind: str = "all", genre: str = "all",
                                   year_bucket: str = "all", lang: str = "all",
                                   sort: str = "latest", page: int = 0):
    data = filter_content(
        kind=kind, genre=genre, year_bucket=year_bucket, lang=lang,
        sort=sort, limit=LIST_PAGE_SIZE, offset=page * LIST_PAGE_SIZE,
    )
    total, items = data["total"], data["items"]
    if not items and page > 0:
        page = 0
        data = filter_content(
            kind=kind, genre=genre, year_bucket=year_bucket, lang=lang,
            sort=sort, limit=LIST_PAGE_SIZE, offset=0,
        )
        items = data["items"]
    kb = filter_keyboard(items, total, page, LIST_PAGE_SIZE, kind, genre, year_bucket, lang, sort)
    await edit_or_send(target, _filter_summary_text(total, kind, genre, year_bucket, lang, sort), kb)


@router.message(F.text == BTN_MENU_CATALOG, F.chat.type == "private", default_state)
async def compact_catalog_button(message: Message):
    if not await _gate_ok(message.chat.id, message.from_user.id):
        return
    await _show_filtered_catalog(message)


@router.callback_query(F.data == "cat_menu")
async def catalog_menu_callback(callback: CallbackQuery):
    if not await _gate_ok(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    await _show_filtered_catalog(callback)


@router.callback_query(F.data.startswith("flt:"))
async def filter_apply_callback(callback: CallbackQuery):
    if not await _gate_ok(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    parts = callback.data.split(":")
    if len(parts) != 7:
        await callback.answer()
        return
    _, kind, genre, year_bucket, lang, sort, page_str = parts
    await _show_filtered_catalog(callback, kind, genre, year_bucket, lang, sort, int(page_str))


@router.callback_query(F.data.startswith("flt_g:"))
async def filter_pick_genre(callback: CallbackQuery):
    _, kind, year_bucket, lang, sort = callback.data.split(":", 4)
    rows, row = [], []
    for key, label in GENRE_CHOICES:
        row.append(InlineKeyboardButton(
            text=label,
            callback_data=f"flt:{kind}:{key}:{year_bucket}:{lang}:{sort}:0",
        ))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"flt:{kind}:all:{year_bucket}:{lang}:{sort}:0")])
    await edit_or_send(callback, "🎭 <b>Janrni tanlang:</b>", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("flt_y:"))
async def filter_pick_year(callback: CallbackQuery):
    _, kind, genre, lang, sort = callback.data.split(":", 4)
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"flt:{kind}:{genre}:{key}:{lang}:{sort}:0")]
        for key, label in YEAR_CHOICES
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"flt:{kind}:{genre}:all:{lang}:{sort}:0")])
    await edit_or_send(callback, "📅 <b>Yil oralig'ini tanlang:</b>", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("flt_l:"))
async def filter_pick_lang(callback: CallbackQuery):
    _, kind, genre, year_bucket, sort = callback.data.split(":", 4)
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"flt:{kind}:{genre}:{year_bucket}:{key}:{sort}:0")]
        for key, label in LANG_CHOICES
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"flt:{kind}:{genre}:{year_bucket}:all:{sort}:0")])
    await edit_or_send(callback, "🌐 <b>Tilni tanlang:</b>", InlineKeyboardMarkup(inline_keyboard=rows))


# ============ KO'RISH TARIXI ============
@router.callback_query(F.data.startswith("history:"))
async def watch_history_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    if not await _gate_ok(callback.message.chat.id, uid):
        await callback.answer()
        return
    page = int(callback.data.split(":", 1)[1])
    data = get_watch_history(uid, limit=LIST_PAGE_SIZE, offset=page * LIST_PAGE_SIZE)
    total, items = data["total"], data["items"]
    if not total:
        await callback.answer("📜 Ko'rish tarixingiz hali bo'sh.", show_alert=True)
        return
    if not items and page > 0:
        page = 0
        items = get_watch_history(uid, limit=LIST_PAGE_SIZE, offset=0)["items"]

    rows = []
    for item in items:
        icon = "🎬" if item["kind"] == "movie" else "📺"
        if item["kind"] == "series" and item.get("season", 0) > 0 and item.get("episode", 0) > 0:
            suffix = f" ({item['season']}-m {item['episode']}-q)"
            cb = f"ep:{item['code']}:{item['season']}:{item['episode']}"
        else:
            suffix = ""
            cb = f"pick:{item['code']}"
        rows.append([InlineKeyboardButton(text=f"{icon} {item['title']}{suffix}"[:60], callback_data=cb)])

    total_pages = max(1, (total + LIST_PAGE_SIZE - 1) // LIST_PAGE_SIZE)
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"history:{page - 1}"))
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"history:{page + 1}"))
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")])

    await edit_or_send(
        callback,
        f"📜 <b>Ko'rish tarixingiz</b> (jami: {total})\n\nDavom ettirish uchun ustiga bosing:",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


# ============ KAYFIYAT BO'YICHA AQLLI TAVSIYA ============
MOOD_OPTIONS = [
    ("fun", "😂 Kulgi / Yengil"),
    ("adrenaline", "💥 Adrenalin / Jangari"),
    ("deep", "🧠 Chuqur ma'noli"),
    ("chill", "💕 Romantik / Iliq"),
    ("scary", "👻 Qo'rqinchli / Sirli"),
]


@router.callback_query(F.data == "mood_start")
async def mood_start_callback(callback: CallbackQuery):
    if not await _gate_ok(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    rows = [[InlineKeyboardButton(text=lbl, callback_data=f"mood_m:{key}")] for key, lbl in MOOD_OPTIONS]
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")])
    await edit_or_send(
        callback,
        "🧠 <b>Aqlli Kino Tanlovchi</b>\n\n1/2 — Hozirgi kayfiyatingiz qanday?",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("mood_m:"))
async def mood_kind_callback(callback: CallbackQuery):
    mood = callback.data.split(":", 1)[1]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🎬 Kino", callback_data=f"mood_k:{mood}:movie"),
            InlineKeyboardButton(text="📺 Serial", callback_data=f"mood_k:{mood}:series"),
        ],
        [InlineKeyboardButton(text="🎯 Farqi yo'q (Hammasi)", callback_data=f"mood_k:{mood}:all")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="mood_start")],
    ])
    await edit_or_send(callback, "🧠 <b>Aqlli Kino Tanlovchi</b>\n\n2/2 — Nima tomosha qilmoqchisiz?", kb)


@router.callback_query(F.data.startswith("mood_k:"))
async def mood_result_callback(callback: CallbackQuery):
    _, mood, kind = callback.data.split(":", 2)
    picks = get_mood_recommendations(mood, kind=kind, limit=3)
    if not picks:
        await callback.answer("😔 Mos kontent topilmadi.", show_alert=True)
        return
    rows = []
    for item in picks:
        icon = "🎬" if item["kind"] == "movie" else "📺"
        rt = f" ⭐{item['rating_imdb']}" if item.get("rating_imdb") else ""
        rows.append([InlineKeyboardButton(
            text=f"{icon} {item['title']}{rt} [{item['code']}]"[:60],
            callback_data=f"pick:{item['code']}",
        )])
    rows.append([
        InlineKeyboardButton(text="🔄 Qayta tanlash", callback_data="mood_start"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"),
    ])
    mood_name = dict(MOOD_OPTIONS).get(mood, mood)
    await edit_or_send(
        callback,
        f"🎯 <b>Siz uchun tanlandi</b> ({mood_name}):\n\nTomosha qilish uchun tanlang 👇",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


# ============ BAHOLASH, OBUNA, O'XSHASHLAR VA QISMLAR RO'YXATI ============
def _card_keyboard_for(kind: str, code: str, user_id: int):
    if kind == "movie":
        movie = get_movie(code)
        return movie_keyboard(movie, user_id=user_id, bot_username=hooks.bot_username) if movie else None
    series = get_series(code)
    if not series:
        return None
    return seasons_keyboard(
        code, series["seasons_count"], user_id=user_id,
        bot_username=hooks.bot_username, title=series["title"], series=series,
    )


@router.callback_query(F.data.startswith("rate_open:"))
async def rate_open_callback(callback: CallbackQuery):
    _, kind, code = callback.data.split(":", 2)
    try:
        await callback.message.edit_reply_markup(reply_markup=rating_keyboard(kind, code))
    except Exception:
        pass
    await callback.answer("⭐ 1 dan 5 gacha baho bering!")


@router.callback_query(F.data.startswith("rate_back:"))
async def rate_back_callback(callback: CallbackQuery):
    _, kind, code = callback.data.split(":", 2)
    kb = _card_keyboard_for(kind, code, callback.from_user.id)
    if kb:
        try:
            await callback.message.edit_reply_markup(reply_markup=kb)
        except Exception:
            pass
    await callback.answer()


@router.callback_query(F.data.startswith("rate:"))
async def rate_save_callback(callback: CallbackQuery):
    _, kind, code, score_str = callback.data.split(":", 3)
    uid = callback.from_user.id
    st = set_rating(uid, kind, code, int(score_str))
    xp_note = ""
    if st.get("is_new"):
        add_xp(uid, 5)
        xp_note = " (+5 XP!)"
    kb = _card_keyboard_for(kind, code, uid)
    if kb:
        try:
            await callback.message.edit_reply_markup(reply_markup=kb)
        except Exception:
            pass
    await callback.answer(f"⭐ Bahoyingiz saqlandi! O'rtacha: {st['avg']:.1f}/5 ({st['count']} ovoz){xp_note}")


@router.callback_query(F.data.startswith("ep_react:"))
async def episode_react_callback(callback: CallbackQuery):
    _, code, s_str, e_str, val_str = callback.data.split(":", 4)
    uid = callback.from_user.id
    s_num, e_num, val = int(s_str), int(e_str), int(val_str)
    res = toggle_episode_reaction(uid, code, s_num, e_num, val)
    try:
        await callback.message.edit_reply_markup(
            reply_markup=episode_player_keyboard(code, s_num, e_num, user_id=uid)
        )
    except Exception:
        pass
    if res["user_reaction"] == 1:
        await callback.answer("👍 Qism yoqdi!")
    elif res["user_reaction"] == -1:
        await callback.answer("👎 Reaksiya saqlandi")
    else:
        await callback.answer("Reaksiya olib tashlandi")


@router.message(Command("passport"), F.chat.type == "private")
async def passport_command(message: Message):
    png = generate_passport_png(message.from_user.id, message.from_user.full_name)
    await message.answer_photo(
        BufferedInputFile(png, filename="kinoman_passport.png"),
        caption="🪪 <b>Sizning Kinoman Pasportingiz!</b>\nDo'stlaringiz bilan ulashing va unvoningizni oshiring 🎬",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ]),
    )


@router.callback_query(F.data == "passport_send")
async def passport_callback(callback: CallbackQuery):
    await callback.answer("🪪 Pasport tayyorlanmoqda...")
    png = generate_passport_png(callback.from_user.id, callback.from_user.full_name)
    await callback.message.answer_photo(
        BufferedInputFile(png, filename="kinoman_passport.png"),
        caption="🪪 <b>Sizning Kinoman Pasportingiz!</b>\nDo'stlaringiz bilan ulashing va unvoningizni oshiring 🎬",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ]),
    )


@router.callback_query(F.data.startswith("sub_ep:"))
async def sub_episode_callback(callback: CallbackQuery):
    _, kind, code = callback.data.split(":", 2)
    uid = callback.from_user.id
    subscribed = toggle_content_subscription(uid, kind, code)
    # Kartochka yoki pleyer tugmalarini yangilash
    try:
        if callback.message.video:
            # Video ostida (qism pleyeri) bosilgan bo'lsa, matnni tekshiramiz
            cap = callback.message.caption or ""
            m = re.search(r"(\d+)-mavsum\s*\|\s*🎬\s*(\d+)-qism", cap)
            if m:
                s_num, e_num = int(m.group(1)), int(m.group(2))
                await callback.message.edit_reply_markup(
                    reply_markup=episode_player_keyboard(code, s_num, e_num, user_id=uid)
                )
        else:
            kb = _card_keyboard_for(kind, code, uid)
            if kb:
                await callback.message.edit_reply_markup(reply_markup=kb)
    except Exception:
        pass
    await callback.answer(
        "🔔 Yangi qism qo'shilganda sizga xabar beramiz!" if subscribed else "🔕 Bildirishnoma o'chirildi"
    )


@router.callback_query(F.data.startswith("similar:"))
async def similar_callback(callback: CallbackQuery):
    _, kind, code = callback.data.split(":", 2)
    items = get_similar_content(kind, code, limit=6)
    if not items:
        await callback.answer("🎭 Hozircha o'xshash kontent topilmadi.", show_alert=True)
        return
    rows = []
    for item in items:
        icon = "🎬" if item["kind"] == "movie" else "📺"
        yr = f" ({item['year']})" if item.get("year") else ""
        rows.append([InlineKeyboardButton(
            text=f"{icon} {item['title']}{yr} [{item['code']}]"[:60],
            callback_data=f"pick:{item['code']}",
        )])
    await callback.answer()
    await callback.message.answer(
        "🎭 <b>Shunga o'xshash tavsiyalar:</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("ep_list:"))
async def episode_list_from_player(callback: CallbackQuery):
    _, code, season_str = callback.data.split(":", 2)
    season = int(season_str)
    series = get_series(code)
    if not series:
        await callback.answer("❌ Serial topilmadi.", show_alert=True)
        return
    episodes = get_episodes(code, season)
    if not episodes:
        await callback.answer("❌ Bu mavsumda qismlar yo'q.", show_alert=True)
        return
    await callback.answer()
    await callback.message.answer(
        f"📺 <b>{escape(series['title'])}</b> — {season}-mavsum qismlari:",
        parse_mode="HTML",
        reply_markup=episodes_keyboard(code, season, episodes, page=0),
    )
