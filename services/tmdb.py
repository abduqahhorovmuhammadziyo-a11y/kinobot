"""TMDB API orqali kino va serial ma'lumotlarini avtomatik yuklash servisi."""

import asyncio
import json
from html import escape
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from config import TMDB_API_KEY

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w780"

_LANG_MAP = {
    "en": "Inglizcha",
    "ru": "Ruscha",
    "uz": "O'zbekcha",
    "tr": "Turkcha",
    "ko": "Koreyscha",
    "ja": "Yaponcha",
    "fr": "Fransuzcha",
    "de": "Nemischa",
    "es": "Ispancha",
    "hi": "Hindcha",
}


def _http_get_json(url: str, timeout: int = 10) -> dict | None:
    req = Request(url, headers={"User-Agent": "UzFilmBot/2.0", "Accept": "application/json"})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_get_bytes(url: str, timeout: int = 15) -> bytes:
    req = Request(url, headers={"User-Agent": "UzFilmBot/2.0"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_tmdb_details(details: dict, kind: str = "movie") -> dict:
    """TMDB API javobini botning strukturali metama'lumotlari va HTML tavsifiga aylantiradi."""
    if kind == "series":
        title = details.get("name") or details.get("original_name") or "Nomsiz serial"
        date_raw = details.get("first_air_date") or ""
        ep_runtimes = details.get("episode_run_time") or []
        duration_min = ep_runtimes[0] if ep_runtimes else None
        seasons_count = details.get("number_of_seasons") or 1
    else:
        title = details.get("title") or details.get("original_title") or "Nomsiz kino"
        date_raw = details.get("release_date") or ""
        duration_min = details.get("runtime") or None
        seasons_count = None

    year = int(date_raw[:4]) if len(date_raw) >= 4 and date_raw[:4].isdigit() else None
    genres_list = [g["name"] for g in (details.get("genres") or []) if g.get("name")]
    genres = ", ".join(genres_list[:4]) if genres_list else None
    countries_list = [c["name"] for c in (details.get("production_countries") or []) if c.get("name")]
    country = ", ".join(countries_list[:2]) if countries_list else None
    orig_lang = details.get("original_language") or ""
    language = _LANG_MAP.get(orig_lang, orig_lang.upper() if orig_lang else None)

    vote_avg = details.get("vote_average")
    rating_imdb = round(float(vote_avg), 1) if vote_avg and float(vote_avg) > 0 else None
    overview = (details.get("overview") or "").strip()
    poster_path = details.get("poster_path")
    poster_url = f"{TMDB_IMG_BASE}{poster_path}" if poster_path else None

    lines = [f"🎬 <b>{escape(title)}</b>"]
    if year:
        lines.append(f"📅 Yili: {year}")
    if genres:
        lines.append(f"🎭 Janri: {escape(genres)}")
    if country:
        lines.append(f"🌍 Davlati: {escape(country)}")
    if language:
        lines.append(f"🌐 Tili: {escape(language)}")
    if rating_imdb:
        lines.append(f"⭐ Reytingi: {rating_imdb}")
    if duration_min:
        lines.append(f"⏱ Davomiyligi: {duration_min} daq")
    if overview:
        short_ov = overview if len(overview) <= 350 else overview[:347].rstrip() + "..."
        lines.append(f"\n📝 {escape(short_ov)}")

    return {
        "title": title,
        "year": year,
        "genres": genres,
        "country": country,
        "language": language,
        "rating_imdb": rating_imdb,
        "duration_min": duration_min,
        "seasons_count": seasons_count,
        "poster_url": poster_url,
        "info": "\n".join(lines),
    }


def _search_tmdb_sync(query: str, kind: str = "movie", api_key: str = "") -> dict | None:
    key = api_key or TMDB_API_KEY
    if not key or not query.strip():
        return None
    endpoint = "tv" if kind == "series" else "movie"
    q = query.strip()

    # Agar to'g'ridan-to'g'ri TMDB ID kiritilgan bo'lsa
    item_id = int(q) if q.isdigit() else None
    if item_id is None:
        for lang in ("uz-UZ", "ru-RU", "en-US"):
            params = urlencode({"api_key": key, "query": q, "language": lang})
            data = _http_get_json(f"{TMDB_BASE}/search/{endpoint}?{params}")
            results = (data or {}).get("results") or []
            if results:
                item_id = results[0]["id"]
                break
    if item_id is None:
        return None

    details = None
    for lang in ("ru-RU", "en-US"):
        params = urlencode({"api_key": key, "language": lang})
        d = _http_get_json(f"{TMDB_BASE}/{endpoint}/{item_id}?{params}")
        if d and (d.get("title") or d.get("name")):
            details = d
            if d.get("overview"):
                break
    if not details:
        return None
    return parse_tmdb_details(details, kind=kind)


async def search_tmdb(query: str, kind: str = "movie") -> dict | None:
    """TMDB dan kino yoki serial ma'lumotlarini asinxron yuklaydi."""
    if not TMDB_API_KEY:
        return None
    return await asyncio.to_thread(_search_tmdb_sync, query, kind, TMDB_API_KEY)


async def download_poster(poster_url: str) -> bytes | None:
    if not poster_url:
        return None
    try:
        return await asyncio.to_thread(_http_get_bytes, poster_url)
    except Exception:
        return None
