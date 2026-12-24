"""Har kuni ertalab Gemini yordamida kun haqida ma'lumot va mos kinotavsiya tayyorlash servisi."""

from datetime import datetime, timedelta, timezone
from html import escape

from config import GEMINI_API_KEY, GEMINI_MODEL
from services.ai_assistant import format_catalog_for_prompt
from services.translator import (
    GEMINI_INTERACTIONS_URL,
    _extract_gemini_text,
    _http_post_json,
    _parse_gemini_json,
)

UZ_TZ = timezone(timedelta(hours=5))

UZ_WEEKDAYS = (
    "dushanba",
    "seshanba",
    "chorshanba",
    "payshanba",
    "juma",
    "shanba",
    "yakshanba",
)

UZ_MONTHS = (
    "",
    "yanvar",
    "fevral",
    "mart",
    "aprel",
    "may",
    "iyun",
    "iyul",
    "avgust",
    "sentabr",
    "oktabr",
    "noyabr",
    "dekabr",
)

_DAILY_DIGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "is_special_day": {"type": "boolean"},
        "day_title": {"type": "string"},
        "day_info": {"type": "string"},
        "code": {"type": "string"},
        "recommendation_text": {"type": "string"},
    },
    "required": [
        "is_special_day",
        "day_title",
        "day_info",
        "code",
        "recommendation_text",
    ],
}


def uz_now() -> datetime:
    return datetime.now(UZ_TZ)


def format_uz_date(dt: datetime | None = None) -> str:
    cur = (dt or uz_now()).astimezone(UZ_TZ)
    month = UZ_MONTHS[cur.month]
    weekday = UZ_WEEKDAYS[cur.weekday()]
    return f"{cur.day}-{month}, {cur.year} ({weekday})"


def is_in_digest_window(
    now_dt: datetime,
    target_hour: int = 8,
    target_minute: int = 0,
    window_minutes: int = 120,
) -> bool:
    """Berilgan vaqt kunlik tavsiya yuborish oynasiga (masalan, 08:00–09:59) tushadimi?"""
    cur = now_dt.astimezone(UZ_TZ)
    now_mins = cur.hour * 60 + cur.minute
    start_mins = max(0, min(23, int(target_hour))) * 60 + max(0, min(59, int(target_minute)))
    delta = now_mins - start_mins
    return 0 <= delta < max(1, int(window_minutes))


def _call_digest_gemini(
    prompt: str,
    api_key: str,
    model: str,
    with_search: bool = False,
    timeout: int = 35,
) -> dict | None:
    payload = {
        "model": model,
        "input": prompt,
        "store": False,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": _DAILY_DIGEST_SCHEMA,
        },
    }
    if with_search:
        payload["tools"] = [{"type": "google_search"}]
    try:
        data = _http_post_json(
            GEMINI_INTERACTIONS_URL,
            payload,
            headers={"x-goog-api-key": api_key},
            timeout=timeout,
        )
    except Exception:
        return None
    raw_text = _extract_gemini_text(data)
    return _parse_gemini_json(raw_text)


def _pick_fallback_item(catalog: list[dict], recent_codes: set[str] | None = None) -> dict | None:
    if not catalog:
        return None
    avoid = recent_codes or set()
    fresh = [item for item in catalog if str(item.get("code")) not in avoid]
    pool = fresh or list(catalog)
    pool.sort(
        key=lambda x: (float(x.get("rating_imdb") or 0.0), int(x.get("views") or 0)),
        reverse=True,
    )
    return pool[0]


def _build_digest_prompt(date_label: str, iso_date: str, catalog_text: str) -> str:
    return (
        "Sen UZFILM kinobotining aqlli, bilimli va samimiy AI muharririsan. "
        "Javobingni FAQAT o'zbek tilida (lotin yozuvida) va JSON formatida qaytar.\n\n"
        f"Bugungi sana (O'zbekiston vaqti): {date_label} [{iso_date}].\n\n"
        "Vazifang:\n"
        "1. Bugungi sana haqida tekshir: O'zbekistonda yoki xalqaro miqyosda haqiqatan ham "
        "muhim bayram, rasmiy/xalqaro kun yoki mashhur tarixiy sana bormi?\n"
        "   - Agar muhim bayram yoki e'tiborga molik maxsus kun bo'lsa: `is_special_day = true`, "
        "`day_title` ga bayram/kunning qisqa nomini yoz, `day_info` ga esa 2–3 qisqa, "
        "qiziqarli va aniq ma'lumot yoz.\n"
        "   - Agar bugun shunchaki oddiy kun bo'lsa (kichik yoki tasodifiy internet bayramlarini "
        "hisobga olma!): `is_special_day = false`, `day_title = \"\"`, `day_info = \"\"` qoldir.\n"
        "2. Quyidagi BAZADAGI mavjud kino/seriallardan bugungi kunga (agar bayram bo'lsa — "
        "mavzusiga mos, oddiy kun bo'lsa — kayfiyatga mos zo'r tanlov!) BITTA eng yaxshisini tanla. "
        "`code` maydoniga FAQAT ro'yxatdagi aniq kodni yoz, o'zingdan kod to'qima!\n"
        "3. `recommendation_text` maydoniga spoylersiz, odamni tomosha qilishga qiziqtiradigan "
        "2–3 qisqa gap yoz (agar maxsus kun bo'lsa, shu kunga bog'lab tavsiya qil; "
        "oddiy kun bo'lsa, shunchaki zo'r kinotavsiya yoz).\n\n"
        "MAVJUD BAZA:\n"
        f"{catalog_text}"
    )


def generate_daily_recommendation(
    catalog: list[dict],
    dt: datetime | None = None,
    recent_codes: set[str] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    use_search: bool = True,
) -> dict | None:
    """Gemini orqali bugungi kun ma'lumoti + bazadan mos kinotavsiyani qaytaradi."""
    if not catalog:
        return None
    key = (GEMINI_API_KEY if api_key is None else api_key).strip()
    if not key:
        return None
    eff_model = (GEMINI_MODEL if model is None else model).strip() or "gemini-3.5-flash-lite"

    cur = (dt or uz_now()).astimezone(UZ_TZ)
    date_label = format_uz_date(cur)
    iso_date = cur.strftime("%Y-%m-%d")

    avoid = recent_codes or set()
    fresh_catalog = [item for item in catalog if str(item.get("code")) not in avoid]
    active_catalog = fresh_catalog if len(fresh_catalog) >= 3 else list(catalog)
    valid_codes = {str(item["code"]) for item in active_catalog}
    all_codes = {str(item["code"]) for item in catalog}

    prompt = _build_digest_prompt(
        date_label=date_label,
        iso_date=iso_date,
        catalog_text=format_catalog_for_prompt(active_catalog, max_items=90),
    )

    parsed = None
    used_search = False
    if use_search:
        parsed = _call_digest_gemini(prompt, key, eff_model, with_search=True, timeout=35)
        if parsed:
            used_search = True
    if not parsed:
        parsed = _call_digest_gemini(prompt, key, eff_model, with_search=False, timeout=28)
    if not parsed:
        return None

    is_special = bool(parsed.get("is_special_day"))
    day_title = str(parsed.get("day_title") or "").strip()[:120]
    day_info = str(parsed.get("day_info") or "").strip()[:400]
    if not is_special or not day_title or not day_info:
        is_special = False
        day_title = ""
        day_info = ""

    code = str(parsed.get("code") or "").strip()
    if code not in valid_codes and code not in all_codes:
        fallback = _pick_fallback_item(active_catalog, avoid)
        if not fallback:
            return None
        code = str(fallback["code"])

    rec_text = str(parsed.get("recommendation_text") or "").strip()[:360]
    if not rec_text:
        rec_text = "Bugun tomosha qilish uchun ajoyib tanlov — vaqtingiz mazmunli o'tsin!"

    return {
        "day_key": iso_date,
        "date_label": date_label,
        "is_special_day": is_special,
        "day_title": day_title,
        "day_info": day_info,
        "code": code,
        "recommendation_text": rec_text,
        "used_search": used_search,
    }


def _truncate(text: str, max_len: int) -> str:
    clean = (text or "").strip()
    if len(clean) <= max_len:
        return clean
    if max_len <= 1:
        return clean[:max_len]
    cut = clean[: max_len - 1].rsplit(" ", 1)[0].strip()
    return (cut or clean[: max_len - 1]).rstrip(".,;:") + "…"


def build_daily_digest_html(
    digest: dict,
    item: dict,
    code: str,
    kind: str = "movie",
    bot_username: str | None = None,
    max_len: int = 1024,
) -> str:
    """Kanal va barcha foydalanuvchilar uchun kunlik post matnini (HTML) tuzadi."""
    is_special = bool(digest.get("is_special_day") and digest.get("day_title") and digest.get("day_info"))
    title = (item.get("title") or f"#{code}").strip()
    kind_icon = "🎬" if kind == "movie" else "📺"
    year_txt = f" ({item['year']})" if item.get("year") else ""

    meta_parts = []
    if item.get("genres"):
        meta_parts.append(f"🎭 {escape(str(item['genres'])[:60])}")
    if item.get("rating_imdb"):
        meta_parts.append(f"⭐ {item['rating_imdb']}")
    if item.get("premium_level", 0) > 0:
        meta_parts.append("💎 Premium")
    meta_line = " • ".join(meta_parts)

    bot_tag = f"@{bot_username.lstrip('@')}" if bot_username else ""
    footer_lines = [f"🔢 Kino kodi: <code>{escape(str(code))}</code>"]
    if bot_tag:
        footer_lines.append(f"🤖 Bot: {escape(bot_tag)}")
    footer = "\n".join(footer_lines)

    rec_text = digest.get("recommendation_text") or ""

    def _assemble(day_info_len: int, rec_len: int) -> str:
        parts: list[str] = []
        if is_special:
            parts.append(f"📅 <b>{escape(digest.get('date_label') or '')}</b>")
            parts.append(f"🎉 <b>{escape(digest['day_title'])}</b>")
            parts.append(escape(_truncate(digest["day_info"], day_info_len)))
            parts.append(f"\n{kind_icon} <b>Bugungi kino-tavsiya:</b> {escape(title)}{escape(year_txt)}")
        else:
            parts.append(f"{kind_icon} <b>Bugungi kino-tavsiya</b>")
            parts.append(f"<b>{escape(title)}</b>{escape(year_txt)}")
        if meta_line:
            parts.append(meta_line)
        if rec_text:
            parts.append(f"\n💡 {escape(_truncate(rec_text, rec_len))}")
        parts.append(f"\n{footer}")
        return "\n".join(parts)

    day_limit, rec_limit = 340, 320
    out = _assemble(day_limit, rec_limit)
    while len(out) > max_len and (day_limit > 100 or rec_limit > 100):
        day_limit = max(100, day_limit - 40)
        rec_limit = max(100, rec_limit - 40)
        out = _assemble(day_limit, rec_limit)
    if len(out) > max_len:
        out = out[: max_len - 1].rstrip() + "…"
    return out
