"""TMDB API orqali kino va serial ma'lumotlari hamda resurslarini avtomatik yuklash servisi."""

import asyncio
import json
import re
from html import escape
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from config import (
    TMDB_API_KEY,
    TMDB_AUTO_TRANSLATE,
    TMDB_DEFAULT_CONTENT_LANGUAGE,
)
from services.translator import (
    translate_country_name,
    translate_movie_text_to_uz,
    translate_query_to_en,
)

TMDB_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p/w780"
TMDB_BACKDROP_BASE = "https://image.tmdb.org/t/p/w1280"

_TMDB_URL_RE = re.compile(r"themoviedb\.org/(movie|tv)/(\d+)", re.IGNORECASE)
_QUERY_YEAR_RE = re.compile(r"^(.*?)\s*\(?((?:19|20)\d{2})\)?\s*$")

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
    "it": "Italyancha",
    "zh": "Xitoycha",
    "ar": "Arabcha",
    "fa": "Forscha",
    "kk": "Qozoqcha",
}

# TMDB (inglizcha va ruscha) janr nomlarini bot filtrlariga mos o'zbekcha nomlarga o'girish
_GENRE_UZ_MAP = {
    # English
    "action": "Jangari",
    "action & adventure": "Jangari, Sarguzasht",
    "adventure": "Sarguzasht",
    "animation": "Multfilm",
    "comedy": "Komediya",
    "crime": "Jinoyat",
    "documentary": "Hujjatli",
    "drama": "Drama",
    "family": "Oilaviy",
    "fantasy": "Fantastika",
    "history": "Tarixiy",
    "horror": "Qo'rqinchli",
    "kids": "Bolalar",
    "music": "Musiqiy",
    "mystery": "Detektiv",
    "romance": "Romantika",
    "science fiction": "Fantastika",
    "sci-fi & fantasy": "Fantastika",
    "thriller": "Triller",
    "tv movie": "Telefilm",
    "war": "Harbiy",
    "war & politics": "Harbiy",
    "western": "Vestern",
    # Russian
    "боевик": "Jangari",
    "боевик и приключения": "Jangari, Sarguzasht",
    "приключения": "Sarguzasht",
    "мультфильм": "Multfilm",
    "комедия": "Komediya",
    "криминал": "Jinoyat",
    "документальный": "Hujjatli",
    "драма": "Drama",
    "семейный": "Oilaviy",
    "фэнтези": "Fantastika",
    "история": "Tarixiy",
    "ужасы": "Qo'rqinchli",
    "детский": "Bolalar",
    "музыка": "Musiqiy",
    "детектив": "Detektiv",
    "мелодрама": "Romantika",
    "фантастика": "Fantastika",
    "нф и фэнтези": "Fantastika",
    "триллер": "Triller",
    "телевизионный фильм": "Telefilm",
    "военный": "Harbiy",
    "война и политика": "Harbiy",
    "вестерн": "Vestern",
}


def is_bearer_token(api_key: str) -> bool:
    """TMDB v4 Read Access Token (JWT) ekanligini tekshiradi."""
    k = (api_key or "").strip()
    return k.startswith("eyJ") and k.count(".") >= 2


def build_tmdb_request(path: str, params: dict | None = None, api_key: str = "") -> Request:
    """v3 api_key yoki v4 Bearer Token bilan TMDB so'rovini tuzadi."""
    key = (api_key or TMDB_API_KEY or "").strip()
    query_params = dict(params or {})
    headers = {"User-Agent": "UzFilmBot/2.0", "Accept": "application/json"}
    if is_bearer_token(key):
        headers["Authorization"] = f"Bearer {key}"
    elif key:
        query_params["api_key"] = key
    qs = urlencode(query_params)
    url = f"{TMDB_BASE}{path}" + (f"?{qs}" if qs else "")
    return Request(url, headers=headers)


def _http_get_json(url_or_req, timeout: int = 10) -> dict | None:
    if isinstance(url_or_req, str):
        req = Request(url_or_req, headers={"User-Agent": "UzFilmBot/2.0", "Accept": "application/json"})
    else:
        req = url_or_req
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_get_bytes(url: str, timeout: int = 15) -> bytes:
    req = Request(url, headers={"User-Agent": "UzFilmBot/2.0"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_tmdb_query(raw: str) -> dict:
    """Qidiruv matnidan TMDB ID, havola yoki (nom, yil) ni ajratadi."""
    text = (raw or "").strip()
    if not text:
        return {"tmdb_id": None, "kind_hint": None, "query": "", "year": None}

    m_url = _TMDB_URL_RE.search(text)
    if m_url:
        kind_hint = "series" if m_url.group(1).lower() == "tv" else "movie"
        return {"tmdb_id": int(m_url.group(2)), "kind_hint": kind_hint, "query": "", "year": None}

    low = text.lower()
    if low.startswith("tmdb:"):
        tail = text.split(":", 1)[1].strip()
        if tail.isdigit():
            return {"tmdb_id": int(tail), "kind_hint": None, "query": "", "year": None}

    if text.isdigit():
        return {"tmdb_id": int(text), "kind_hint": None, "query": "", "year": None}

    m_yr = _QUERY_YEAR_RE.match(text)
    if m_yr and m_yr.group(1).strip():
        return {
            "tmdb_id": None,
            "kind_hint": None,
            "query": m_yr.group(1).strip(),
            "year": int(m_yr.group(2)),
        }

    return {"tmdb_id": None, "kind_hint": None, "query": text, "year": None}


def normalize_genres(raw_genres: list[dict] | list[str]) -> str | None:
    """TMDB janrlarini takrorlanmas holda o'zbekcha (filtrga mos) nomlarga aylantiradi."""
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_genres or []:
        name = item.get("name") if isinstance(item, dict) else str(item)
        name = (name or "").strip()
        if not name:
            continue
        mapped = _GENRE_UZ_MAP.get(name.casefold(), name)
        for part in mapped.split(","):
            p = part.strip()
            key = p.casefold()
            if p and key not in seen:
                seen.add(key)
                out.append(p)
    return ", ".join(out[:4]) if out else None


def extract_best_trailer_url(videos_payload: dict | None) -> str | None:
    """TMDB videos ro'yxatidan eng mos YouTube treyler/tizer havolasini tanlaydi."""
    results = (videos_payload or {}).get("results") or []
    best_score = -1
    best_key = None
    type_weight = {"trailer": 30, "teaser": 20, "clip": 10}
    lang_weight = {"uz": 9, "ru": 7, "en": 5}
    for v in results:
        if (v.get("site") or "").lower() != "youtube":
            continue
        key = (v.get("key") or "").strip()
        if not key:
            continue
        vtype = (v.get("type") or "").lower()
        t_score = type_weight.get(vtype, 0)
        if t_score == 0:
            continue
        score = t_score
        if v.get("official"):
            score += 6
        lang = (v.get("iso_639_1") or "").lower()
        score += lang_weight.get(lang, 1)
        if score > best_score:
            best_score = score
            best_key = key
    return f"https://www.youtube.com/watch?v={best_key}" if best_key else None


def extract_credits_summary(credits_payload: dict | None, details: dict | None = None,
                            kind: str = "movie") -> tuple[str | None, str | None]:
    """Rejissyor (yoki serial yaratuvchisi) va asosiy aktyorlar ro'yxatini ajratadi."""
    director = None
    if kind == "series" and details:
        creators = [c.get("name") for c in (details.get("created_by") or []) if c.get("name")]
        if creators:
            director = ", ".join(creators[:2])
    crew = (credits_payload or {}).get("crew") or []
    if not director:
        directors = [c.get("name") for c in crew if c.get("job") == "Director" and c.get("name")]
        if directors:
            director = ", ".join(directors[:2])

    cast_raw = (credits_payload or {}).get("cast") or []
    cast_list = [c.get("name") for c in cast_raw if c.get("name")][:5]
    cast_names = ", ".join(cast_list) if cast_list else None
    return director, cast_names


def _safe_html_caption(lines: list[str], overview: str, max_len: int = 980) -> str:
    base = "\n".join(lines)
    if not overview:
        return base[:max_len]
    prefix = "\n\n📝 "
    room = max_len - len(base) - len(prefix)
    if room < 40:
        return base[:max_len]
    clean_ov = overview.strip()
    # escape() uzunlikni oshirishi mumkin, shuning uchun xavfsiz qisqartiramiz
    if len(clean_ov) > 350:
        clean_ov = clean_ov[:347].rstrip() + "..."
    while clean_ov and len(escape(clean_ov)) > room:
        clean_ov = clean_ov[:-20].rstrip() + "..."
    return f"{base}{prefix}{escape(clean_ov)}" if clean_ov else base


def build_tmdb_caption(title: str, year: int | None = None, genres: str | None = None,
                       country: str | None = None, language: str | None = None,
                       rating_imdb: float | None = None, duration_min: int | None = None,
                       director: str | None = None, cast_names: str | None = None,
                       overview: str = "", kind: str = "movie",
                       max_len: int = 980) -> str:
    """TMDB strukturali maydonlaridan Telegram HTML kartochka tavsifini tuzadi."""
    lines = [f"🎬 <b>{escape(title or 'Nomsiz')}</b>"]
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
    if director:
        label = "Yaratuvchi" if kind == "series" else "Rejissyor"
        lines.append(f"🎥 {label}: {escape(director)}")
    if cast_names:
        lines.append(f"👥 Rollarda: {escape(cast_names)}")
    return _safe_html_caption(lines, overview, max_len=max_len)


def parse_tmdb_details(details: dict, kind: str = "movie",
                       default_language: str | None = None) -> dict:
    """TMDB API javobini botning strukturali metama'lumotlari va HTML tavsifiga aylantiradi."""
    if kind == "series":
        title = details.get("name") or details.get("original_name") or "Nomsiz serial"
        original_title = details.get("original_name") or title
        date_raw = details.get("first_air_date") or ""
        ep_runtimes = details.get("episode_run_time") or []
        duration_min = ep_runtimes[0] if ep_runtimes else None
        seasons_count = details.get("number_of_seasons") or 1
    else:
        title = details.get("title") or details.get("original_title") or "Nomsiz kino"
        original_title = details.get("original_title") or title
        date_raw = details.get("release_date") or ""
        duration_min = details.get("runtime") or None
        seasons_count = None

    year = int(date_raw[:4]) if len(date_raw) >= 4 and date_raw[:4].isdigit() else None
    genres = normalize_genres(details.get("genres") or [])
    countries_list = []
    for c in (details.get("production_countries") or []):
        cname = translate_country_name(c)
        if cname and cname not in countries_list:
            countries_list.append(cname)
    country = ", ".join(countries_list[:2]) if countries_list else None
    orig_lang = details.get("original_language") or ""
    orig_language_name = _LANG_MAP.get(orig_lang, orig_lang.upper() if orig_lang else None)
    language = (default_language or "").strip() or orig_language_name

    vote_avg = details.get("vote_average")
    rating_imdb = round(float(vote_avg), 1) if vote_avg and float(vote_avg) > 0 else None
    overview = (details.get("overview") or "").strip()

    poster_path = details.get("poster_path")
    poster_url = f"{TMDB_IMG_BASE}{poster_path}" if poster_path else None
    backdrop_path = details.get("backdrop_path")
    backdrop_url = f"{TMDB_BACKDROP_BASE}{backdrop_path}" if backdrop_path else None

    trailer_url = extract_best_trailer_url(details.get("videos"))
    director, cast_names = extract_credits_summary(details.get("credits"), details=details, kind=kind)
    ext_ids = details.get("external_ids") or {}
    imdb_id = (ext_ids.get("imdb_id") or details.get("imdb_id") or "").strip() or None
    tmdb_id = details.get("id")

    info = build_tmdb_caption(
        title=title,
        year=year,
        genres=genres,
        country=country,
        language=language,
        rating_imdb=rating_imdb,
        duration_min=duration_min,
        director=director,
        cast_names=cast_names,
        overview=overview,
        kind=kind,
    )

    return {
        "tmdb_id": tmdb_id,
        "imdb_id": imdb_id,
        "title": title,
        "original_title": original_title,
        "year": year,
        "genres": genres,
        "country": country,
        "language": language,
        "original_language": orig_language_name,
        "rating_imdb": rating_imdb,
        "duration_min": duration_min,
        "seasons_count": seasons_count,
        "director": director,
        "cast_names": cast_names,
        "overview": overview,
        "poster_url": poster_url,
        "backdrop_url": backdrop_url,
        "trailer_url": trailer_url,
        "translation_provider": "none",
        "info": info,
    }


def _extract_meta_dict(result: dict) -> dict:
    """TMDB natijasidan bazaga saqlanadigan metadata lug'atini ajratadi."""
    return {
        "title": result.get("title"),
        "year": result.get("year"),
        "genres": result.get("genres"),
        "country": result.get("country"),
        "language": result.get("language"),
        "rating_imdb": result.get("rating_imdb"),
        "duration_min": result.get("duration_min"),
        "tmdb_id": result.get("tmdb_id"),
        "imdb_id": result.get("imdb_id"),
        "backdrop_url": result.get("backdrop_url"),
        "trailer_url": result.get("trailer_url"),
        "cast_names": result.get("cast_names"),
        "director": result.get("director"),
    }


def _search_tmdb_candidates_sync(query: str, kind: str = "movie", api_key: str = "",
                                 limit: int = 6) -> list[dict]:
    key = (api_key or TMDB_API_KEY or "").strip()
    parsed = parse_tmdb_query(query)
    if not key or (not parsed["query"] and parsed["tmdb_id"] is None):
        return []

    effective_kind = parsed["kind_hint"] or kind
    endpoint = "tv" if effective_kind == "series" else "movie"

    if parsed["tmdb_id"] is not None:
        details = _fetch_tmdb_details_sync(parsed["tmdb_id"], kind=effective_kind, api_key=key)
        if not details:
            return []
        return [{
            "id": details["tmdb_id"],
            "title": details["title"],
            "original_title": details.get("original_title"),
            "year": details.get("year"),
            "rating": details.get("rating_imdb"),
            "poster_url": details.get("poster_url"),
            "kind": effective_kind,
            "direct": True,
            "details": details,
        }]

    orig_query = parsed["query"]
    en_query = translate_query_to_en(orig_query)
    search_queries: list[str] = []
    if en_query:
        search_queries.append(en_query)
    if orig_query and orig_query.casefold() not in {q.casefold() for q in search_queries}:
        search_queries.append(orig_query)

    raw_results = []
    used_query = orig_query
    for q_try in search_queries:
        for lang in ("uz-UZ", "ru-RU", "en-US"):
            params = {"query": q_try, "language": lang, "include_adult": "false"}
            if parsed["year"]:
                year_param = "first_air_date_year" if endpoint == "tv" else "year"
                params[year_param] = parsed["year"]
            req = build_tmdb_request(f"/search/{endpoint}", params, api_key=key)
            data = _http_get_json(req)
            results = (data or {}).get("results") or []
            if results:
                raw_results = results
                used_query = q_try
                break
        if raw_results:
            break

    candidates: list[dict] = []
    for r in raw_results[:limit]:
        if effective_kind == "series":
            title = r.get("name") or r.get("original_name") or "Nomsiz serial"
            orig = r.get("original_name") or title
            date_raw = r.get("first_air_date") or ""
        else:
            title = r.get("title") or r.get("original_title") or "Nomsiz kino"
            orig = r.get("original_title") or title
            date_raw = r.get("release_date") or ""
        year = int(date_raw[:4]) if len(date_raw) >= 4 and date_raw[:4].isdigit() else None
        vote = r.get("vote_average")
        rating = round(float(vote), 1) if vote and float(vote) > 0 else None
        poster_path = r.get("poster_path")
        candidates.append({
            "id": r["id"],
            "title": title,
            "original_title": orig,
            "year": year,
            "rating": rating,
            "poster_url": f"{TMDB_IMG_BASE}{poster_path}" if poster_path else None,
            "kind": effective_kind,
            "direct": False,
            "search_query": used_query,
        })
    return candidates


def _fetch_tmdb_details_sync(tmdb_id: int, kind: str = "movie", api_key: str = "") -> dict | None:
    key = (api_key or TMDB_API_KEY or "").strip()
    if not key or not tmdb_id:
        return None
    endpoint = "tv" if kind == "series" else "movie"

    best = None
    best_videos = None
    best_credits = None
    best_ext = None
    title_lang = None
    overview_lang = None

    # Avval uz-UZ, keyin ru-RU (ruschadan o'zbekchaga tarjima eng sifatli), so'ng en-US
    for lang in ("uz-UZ", "ru-RU", "en-US"):
        params = {
            "language": lang,
            "append_to_response": "videos,credits,external_ids",
            "include_video_language": "uz,ru,en,null",
        }
        req = build_tmdb_request(f"/{endpoint}/{int(tmdb_id)}", params, api_key=key)
        try:
            d = _http_get_json(req)
        except Exception:
            continue
        if not d or not (d.get("title") or d.get("name")):
            continue

        cur_title = (d.get("name") if kind == "series" else d.get("title")) or ""
        cur_overview = (d.get("overview") or "").strip()

        if best is None:
            best = dict(d)
            if cur_title:
                title_lang = lang
            if cur_overview:
                overview_lang = lang
        else:
            if not best.get("overview") and cur_overview:
                best["overview"] = cur_overview
                overview_lang = lang
            if not best.get("genres") and d.get("genres"):
                best["genres"] = d["genres"]
            if not best.get("poster_path") and d.get("poster_path"):
                best["poster_path"] = d["poster_path"]
            if not best.get("backdrop_path") and d.get("backdrop_path"):
                best["backdrop_path"] = d["backdrop_path"]
            # uz-UZ nomi asl (inglizcha) nom bilan bir xil qaytishi mumkin — ru-RU dan tarjima qilish yaxshiroq
            if title_lang == "uz-UZ" and lang == "ru-RU":
                orig_t = (d.get("original_name") if kind == "series" else d.get("original_title")) or ""
                best_t = (best.get("name") if kind == "series" else best.get("title")) or ""
                if best_t and orig_t and best_t.strip().casefold() == orig_t.strip().casefold() and cur_title:
                    if kind == "series":
                        best["name"] = cur_title
                    else:
                        best["title"] = cur_title
                    title_lang = lang

        vids = (d.get("videos") or {}).get("results") or []
        if vids:
            existing = (best_videos or {}).get("results") or []
            seen_keys = {v.get("key") for v in existing if v.get("key")}
            merged = list(existing)
            for v in vids:
                if v.get("key") and v.get("key") not in seen_keys:
                    seen_keys.add(v["key"])
                    merged.append(v)
            best_videos = {"results": merged}

        if not best_credits and (d.get("credits") or {}).get("cast"):
            best_credits = d["credits"]
        if not best_ext and (d.get("external_ids") or {}).get("imdb_id"):
            best_ext = d["external_ids"]

        # Agar tavsif, treyler va aktyorlar to'liq topilgan bo'lsa — qo'shimcha so'rov shart emas
        if best.get("overview") and extract_best_trailer_url(best_videos) and best_credits:
            break

    if not best:
        return None
    if best_videos:
        best["videos"] = best_videos
    if best_credits:
        best["credits"] = best_credits
    if best_ext:
        best["external_ids"] = best_ext
    parsed = parse_tmdb_details(best, kind=kind, default_language=TMDB_DEFAULT_CONTENT_LANGUAGE)

    if TMDB_AUTO_TRANSLATE:
        src_lang = overview_lang or title_lang or "auto"
        tr = translate_movie_text_to_uz(
            title=parsed["title"],
            overview=parsed.get("overview", ""),
            source_lang=src_lang,
            has_uz_title=(title_lang == "uz-UZ"),
            has_uz_overview=(overview_lang == "uz-UZ"),
        )
        parsed["translation_provider"] = tr["provider"]
        if tr["provider"] in ("gemini", "google"):
            parsed["title"] = tr["title"] or parsed["title"]
            parsed["overview"] = tr["overview"]
            parsed["info"] = build_tmdb_caption(
                title=parsed["title"],
                year=parsed.get("year"),
                genres=parsed.get("genres"),
                country=parsed.get("country"),
                language=parsed.get("language"),
                rating_imdb=parsed.get("rating_imdb"),
                duration_min=parsed.get("duration_min"),
                director=parsed.get("director"),
                cast_names=parsed.get("cast_names"),
                overview=parsed.get("overview", ""),
                kind=kind,
            )
    return parsed


def _search_tmdb_sync(query: str, kind: str = "movie", api_key: str = "") -> dict | None:
    candidates = _search_tmdb_candidates_sync(query, kind=kind, api_key=api_key, limit=1)
    if not candidates:
        return None
    first = candidates[0]
    if first.get("details"):
        return first["details"]
    return _fetch_tmdb_details_sync(first["id"], kind=first["kind"], api_key=api_key)


async def search_tmdb_candidates(query: str, kind: str = "movie", limit: int = 6) -> list[dict]:
    """TMDB dan bir nechta mos natijalarni asinxron qaytaradi."""
    if not TMDB_API_KEY:
        return []
    return await asyncio.to_thread(_search_tmdb_candidates_sync, query, kind, TMDB_API_KEY, limit)


async def fetch_tmdb_details(tmdb_id: int, kind: str = "movie") -> dict | None:
    """TMDB ID bo'yicha to'liq ma'lumot, poster, backdrop, aktyorlar va treylerni yuklaydi."""
    if not TMDB_API_KEY:
        return None
    return await asyncio.to_thread(_fetch_tmdb_details_sync, tmdb_id, kind, TMDB_API_KEY)


async def search_tmdb(query: str, kind: str = "movie") -> dict | None:
    """TMDB dan eng mos kino yoki serial ma'lumotlarini asinxron yuklaydi."""
    if not TMDB_API_KEY:
        return None
    return await asyncio.to_thread(_search_tmdb_sync, query, kind, TMDB_API_KEY)


async def download_poster(poster_url: str | None) -> bytes | None:
    if not poster_url:
        return None
    try:
        return await asyncio.to_thread(_http_get_bytes, poster_url)
    except Exception:
        return None


def extract_meta_dict(result: dict) -> dict:
    return _extract_meta_dict(result)


def validate_trailer_url(text: str) -> str | None:
    """Qo'lda yuborilgan treyler havolasini tekshiradi (http/https)."""
    s = (text or "").strip()
    if s.startswith(("https://", "http://")) and " " not in s and len(s) <= 500:
        return s
    return None
