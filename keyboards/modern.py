"""Zamonaviy va ixcham foydalanuvchi klaviaturalari."""

from urllib.parse import quote
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo

from config import EP_PAGE_SIZE, TOKEN_EMOJI, WEBAPP_URL
from db import (
    is_favorite,
    get_rating_stats,
    get_last_watched,
    get_last_watched_for_series,
    is_content_subscribed,
    get_adjacent_episodes,
    count_reviews,
    get_episode_reactions,
)
from services.metadata import GENRE_CHOICES, YEAR_CHOICES, LANG_CHOICES

BTN_MENU_HOME = "🏠 Bosh menyu"
BTN_MENU_CATALOG = "🎬 Katalog"
BTN_MENU_SEARCH = "🔍 Qidirish"
BTN_MENU_PROFILE = "👤 Kabinetim"
BTN_MENU_PREMIUM = "💎 Premium"


def compact_user_reply_panel() -> ReplyKeyboardMarkup:
    """Obunachi uchun faqat eng asosiy 3 ta tugmadan iborat ixcham pastki panel."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=BTN_MENU_HOME),
                KeyboardButton(text=BTN_MENU_CATALOG),
                KeyboardButton(text=BTN_MENU_SEARCH),
            ],
        ],
        resize_keyboard=True,
        input_field_placeholder="Kino kodi (1001) yoki nomini yozing...",
    )


def dashboard_keyboard(user_id: int | None = None) -> InlineKeyboardMarkup:
    rows = []
    if WEBAPP_URL.startswith("https://"):
        rows.append([InlineKeyboardButton(
            text="📱 Ilovani ochish (UZFILM App)",
            web_app=WebAppInfo(url=f"{WEBAPP_URL}/app"),
        )])
    if user_id is not None:
        last = get_last_watched(user_id)
        if last:
            if last["kind"] == "series" and last["season"] > 0 and last["episode"] > 0:
                label = f"▶️ Davom ettirish: {last['title']} ({last['season']}-m {last['episode']}-q)"
                cb = f"ep:{last['code']}:{last['season']}:{last['episode']}"
            else:
                label = f"▶️ Oxirgi ko'rilgan: {last['title']}"
                cb = f"pick:{last['code']}"
            rows.append([InlineKeyboardButton(text=label[:60], callback_data=cb)])

    rows.extend([
        [
            InlineKeyboardButton(text="🤖 AI Rejim (Yangi ✨)", callback_data="ai_menu"),
        ],
        [
            InlineKeyboardButton(text="🎬 Katalog & Filtr", callback_data="cat_menu"),
            InlineKeyboardButton(text="🔍 Tezkor qidirish", switch_inline_query_current_chat=""),
        ],
        [
            InlineKeyboardButton(text="🧠 Menga kino tanla", callback_data="mood_start"),
            InlineKeyboardButton(text="🎮 Kino-O'yinlar", callback_data="game_hub"),
        ],
        [
            InlineKeyboardButton(text="🔥 Top kinolar", callback_data="top:0"),
            InlineKeyboardButton(text="❤️ Sevimlilar", callback_data="fav_list:0"),
        ],
        [
            InlineKeyboardButton(text="📜 Tarixim", callback_data="history:0"),
            InlineKeyboardButton(text="💎 Premium", callback_data="buy_premium"),
        ],
        [
            InlineKeyboardButton(text=f"🎁 Tekin {TOKEN_EMOJI}", callback_data="w_free"),
            InlineKeyboardButton(text="👤 Kabinetim", callback_data="profile_open"),
        ],
        [
            InlineKeyboardButton(text="📨 Aloqa / Buyurtma", callback_data="contact_menu"),
        ],
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _fav_button(user_id: int, kind: str, code: str) -> InlineKeyboardButton:
    text = "💔 Sevimlidan olish" if is_favorite(user_id, kind, code) else "❤️ Sevimli"
    return InlineKeyboardButton(text=text, callback_data=f"fav:{kind}:{code}")


def _rate_button(kind: str, code: str) -> InlineKeyboardButton:
    st = get_rating_stats(kind, code)
    text = f"⭐ {st['avg']:.1f}/5 ({st['count']})" if st["count"] > 0 else "⭐ Baholash"
    return InlineKeyboardButton(text=text, callback_data=f"rate_open:{kind}:{code}")


def _share_button(code: str, title: str, bot_username: str | None) -> InlineKeyboardButton | None:
    if not bot_username:
        return None
    return InlineKeyboardButton(text="📤 Ulashish", switch_inline_query=f"share_{code}")


def _reviews_button(kind: str, code: str) -> InlineKeyboardButton:
    cnt = count_reviews(kind, code)
    text = f"💬 Sharhlar ({cnt})" if cnt > 0 else "💬 Sharhlar"
    return InlineKeyboardButton(text=text, callback_data=f"rev_list:{kind}:{code}")


def trailer_buttons(item: dict, kind: str) -> list[InlineKeyboardButton]:
    """Qisqa video (Telegram) va/yoki TMDB YouTube treyler tugmalarini qaytaradi."""
    btns: list[InlineKeyboardButton] = []
    if item.get("trailer_video_file_id"):
        btns.append(InlineKeyboardButton(
            text="🎞 Qisqa video",
            callback_data=f"trailer:{kind}:{item['code']}",
        ))
    t_url = (item.get("trailer_url") or "").strip()
    if t_url.startswith(("https://", "http://")):
        label = "▶️ Treyler (YouTube)" if "youtu" in t_url.lower() else "▶️ Treyler"
        btns.append(InlineKeyboardButton(text=label, url=t_url))
    return btns


def movie_keyboard(movie: dict, user_id: int | None = None,
                   bot_username: str | None = None) -> InlineKeyboardMarkup:
    code = movie["code"]
    if movie.get("hd_video_file_id"):
        hd_btn = InlineKeyboardButton(text="🎞 1080p da ko'rish", callback_data=f"hd:{code}")
    else:
        hd_btn = InlineKeyboardButton(text="🚫 1080p holati yo'q", callback_data="hd_none")
    rows = [[hd_btn]]
    t_btns = trailer_buttons(movie, "movie")
    if t_btns:
        rows.append(t_btns)
    if user_id is not None:
        rows.append([_rate_button("movie", code), _fav_button(user_id, "movie", code)])
    extra_row = [
        InlineKeyboardButton(text="🎭 O'xshashlar", callback_data=f"similar:movie:{code}"),
        InlineKeyboardButton(text="🤖 AI tahlil", callback_data=f"ai_info:movie:{code}"),
    ]
    rows.append(extra_row)
    foot_row = [_reviews_button("movie", code)]
    share_btn = _share_button(code, movie.get("title", f"#{code}"), bot_username)
    if share_btn:
        foot_row.append(share_btn)
    rows.append(foot_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def seasons_keyboard(code: str, seasons_count: int, user_id: int | None = None,
                     bot_username: str | None = None, title: str = "",
                     series: dict | None = None) -> InlineKeyboardMarkup:
    rows = []
    if series:
        t_btns = trailer_buttons(series, "series")
        if t_btns:
            rows.append(t_btns)
    if user_id is not None:
        last = get_last_watched_for_series(user_id, code)
        if last:
            rows.append([InlineKeyboardButton(
                text=f"▶️ Davom ettirish: {last['season']}-mavsum {last['episode']}-qism",
                callback_data=f"ep:{code}:{last['season']}:{last['episode']}",
            )])

    row = []
    for s in range(1, seasons_count + 1):
        row.append(InlineKeyboardButton(text=f"{s}-mavsum", callback_data=f"season:{code}:{s}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)

    if user_id is not None:
        sub_txt = (
            "🔕 Yangi qism xabari: Yoqilgan"
            if is_content_subscribed(user_id, "series", code)
            else "🔔 Yangi qism chiqsa xabar ber"
        )
        rows.append([InlineKeyboardButton(text=sub_txt, callback_data=f"sub_ep:series:{code}")])
        rows.append([_rate_button("series", code), _fav_button(user_id, "series", code)])

    extra_row = [
        InlineKeyboardButton(text="🎭 O'xshashlar", callback_data=f"similar:series:{code}"),
        InlineKeyboardButton(text="🤖 AI tahlil", callback_data=f"ai_info:series:{code}"),
    ]
    rows.append(extra_row)
    foot_row = [_reviews_button("series", code)]
    share_btn = _share_button(code, title or f"#{code}", bot_username)
    if share_btn:
        foot_row.append(share_btn)
    rows.append(foot_row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def episodes_keyboard(code: str, season: int, episodes: list, page: int = 0) -> InlineKeyboardMarkup:
    total_pages = max(1, (len(episodes) + EP_PAGE_SIZE - 1) // EP_PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    chunk = episodes[page * EP_PAGE_SIZE:(page + 1) * EP_PAGE_SIZE]
    rows, row = [], []
    for ep in chunk:
        n = ep["episode_number"]
        row.append(InlineKeyboardButton(text=f"{n}-qism", callback_data=f"ep:{code}:{season}:{n}"))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"spage:{code}:{season}:{page - 1}"))
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"spage:{code}:{season}:{page + 1}"))
        rows.append(nav)
    rows.append([
        InlineKeyboardButton(text=f"📥 Hammasini ({len(episodes)})", callback_data=f"ep_all:{code}:{season}"),
        InlineKeyboardButton(text="⬅️ Mavsumlar", callback_data=f"sback:{code}"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def episode_player_keyboard(code: str, season: int, episode: int,
                            user_id: int | None = None) -> InlineKeyboardMarkup:
    adj = get_adjacent_episodes(code, season, episode)
    rows = []
    nav = []
    if adj["prev"]:
        ps, pe = adj["prev"]
        nav.append(InlineKeyboardButton(text=f"⬅️ {ps}-m {pe}-q", callback_data=f"ep:{code}:{ps}:{pe}"))
    if adj["next"]:
        ns, ne = adj["next"]
        nav.append(InlineKeyboardButton(text=f"Keyingi ({ns}-m {ne}-q) ➡️", callback_data=f"ep:{code}:{ns}:{ne}"))
    if nav:
        rows.append(nav)

    react = get_episode_reactions(code, season, episode)
    like_txt = f"👍 {react['likes']}" if react["likes"] else "👍"
    dislike_txt = f"👎 {react['dislikes']}" if react["dislikes"] else "👎"
    rows.append([
        InlineKeyboardButton(text=like_txt, callback_data=f"ep_react:{code}:{season}:{episode}:1"),
        InlineKeyboardButton(text=dislike_txt, callback_data=f"ep_react:{code}:{season}:{episode}:-1"),
    ])

    bottom = [InlineKeyboardButton(text=f"📋 {season}-mavsum qismlari", callback_data=f"ep_list:{code}:{season}")]
    if user_id is not None:
        sub_txt = "🔕 Xabar: Yoq" if is_content_subscribed(user_id, "series", code) else "🔔 Yangi qism"
        bottom.append(InlineKeyboardButton(text=sub_txt, callback_data=f"sub_ep:series:{code}"))
    rows.append(bottom)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def rating_keyboard(kind: str, code: str) -> InlineKeyboardMarkup:
    stars = [
        InlineKeyboardButton(text=f"{i}⭐", callback_data=f"rate:{kind}:{code}:{i}")
        for i in range(1, 6)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[
        stars,
        [InlineKeyboardButton(text="✍️ Qisqa sharh yozish", callback_data=f"rev_add:{kind}:{code}")],
        [InlineKeyboardButton(text="⬅️ Bekor qilish", callback_data=f"rate_back:{kind}:{code}")],
    ])


def filter_keyboard(items: list, total: int, page: int, page_size: int,
                    kind: str, genre: str, year_bucket: str, lang: str,
                    sort: str) -> InlineKeyboardMarkup:
    kind_lbl = {"all": "Hammasi", "movie": "🎬 Kinolar", "series": "📺 Seriallar"}[kind]
    sort_lbl = {"latest": "🆕 Yangi", "top": "🔥 Top", "rating": "⭐ Reyting"}[sort]
    genre_lbl = dict(GENRE_CHOICES).get(genre, "🎭 Janr")
    year_lbl = dict(YEAR_CHOICES).get(year_bucket, "📅 Yil")
    lang_lbl = dict(LANG_CHOICES).get(lang, "🌐 Til")

    next_kind = {"all": "movie", "movie": "series", "series": "all"}[kind]
    next_sort = {"latest": "top", "top": "rating", "rating": "latest"}[sort]

    rows = [
        [
            InlineKeyboardButton(text=f"Tur: {kind_lbl}", callback_data=f"flt:{next_kind}:{genre}:{year_bucket}:{lang}:{sort}:0"),
            InlineKeyboardButton(text=f"Saralash: {sort_lbl}", callback_data=f"flt:{kind}:{genre}:{year_bucket}:{lang}:{next_sort}:0"),
        ],
        [
            InlineKeyboardButton(text=genre_lbl, callback_data=f"flt_g:{kind}:{year_bucket}:{lang}:{sort}"),
            InlineKeyboardButton(text=year_lbl, callback_data=f"flt_y:{kind}:{genre}:{lang}:{sort}"),
            InlineKeyboardButton(text=lang_lbl, callback_data=f"flt_l:{kind}:{genre}:{year_bucket}:{sort}"),
        ],
    ]

    for item in items:
        icon = "🎬" if item["kind"] == "movie" else "📺"
        lock = " 🔒" if item["premium_level"] > 0 else ""
        yr = f" ({item['year']})" if item.get("year") else ""
        rt = f" ⭐{item['rating_imdb']}" if item.get("rating_imdb") else ""
        label = f"{icon}{lock} {item['title']}{yr}{rt} [{item['code']}]"
        rows.append([InlineKeyboardButton(text=label[:60], callback_data=f"pick:{item['code']}")])

    total_pages = max(1, (total + page_size - 1) // page_size)
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(
                text="⬅️ Oldingi",
                callback_data=f"flt:{kind}:{genre}:{year_bucket}:{lang}:{sort}:{page - 1}",
            ))
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{total_pages}", callback_data="noop"))
        if page < total_pages - 1:
            nav.append(InlineKeyboardButton(
                text="Keyingi ➡️",
                callback_data=f"flt:{kind}:{genre}:{year_bucket}:{lang}:{sort}:{page + 1}",
            ))
        rows.append(nav)

    bottom = []
    if any(v != "all" for v in (kind, genre, year_bucket, lang)) or sort != "latest":
        bottom.append(InlineKeyboardButton(text="🔄 Filtrni tozalash", callback_data="flt:all:all:all:all:latest:0"))
    bottom.append(InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"))
    rows.append(bottom)
    return InlineKeyboardMarkup(inline_keyboard=rows)
