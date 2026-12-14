"""Kontent metama'lumotlarini ajratish, formatlash va filtr jadvallari."""

import re
from html import escape, unescape

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
_RATING_RE = re.compile(r"(?:imdb|reyting|rating|⭐)[^\d\n]{0,12}(\d(?:\.\d)?)", re.IGNORECASE)
_DURATION_RE = re.compile(r"(\d{2,3})\s*(?:daq|min|m\b|minut)", re.IGNORECASE)

GENRE_CHOICES = [
    ("all", "🎭 Barcha janrlar"),
    ("jangari", "💥 Jangari"),
    ("komediya", "😂 Komediya"),
    ("drama", "🎭 Drama"),
    ("fantastika", "🚀 Fantastika"),
    ("qorqinchli", "👻 Qo'rqinchli"),
    ("triller", "🔪 Triller"),
    ("romantika", "💕 Romantika"),
    ("multfilm", "🧸 Multfilm"),
    ("sarguzasht", "🧭 Sarguzasht"),
    ("detektiv", "🕵️ Detektiv"),
    ("tarixiy", "🏛 Tarixiy"),
]

YEAR_CHOICES = [
    ("all", "📅 Barcha yillar"),
    ("2025", "🆕 2025–2026"),
    ("2023", "📆 2023–2024"),
    ("2020", "📆 2020–2022"),
    ("old", "🎞 2019 va oldingi"),
]

LANG_CHOICES = [
    ("all", "🌐 Barcha tillar"),
    ("ozbek", "🇺🇿 O'zbekcha"),
    ("rus", "🇷🇺 Ruscha"),
    ("ingliz", "🇬🇧 Inglizcha"),
]

MOOD_GENRE_MAP = {
    "fun": ["komediya", "multfilm", "sarguzasht"],
    "adrenaline": ["jangari", "triller", "fantastika"],
    "deep": ["drama", "detektiv", "tarixiy"],
    "chill": ["romantika", "sarguzasht", "fantastika"],
    "scary": ["qorqinchli", "triller", "detektiv"],
}


def strip_html(text: str) -> str:
    return unescape(_HTML_TAG_RE.sub(" ", text or "")).strip()


def extract_title(info: str, code: str) -> str:
    clean = unescape(_HTML_TAG_RE.sub("", info or ""))
    for line in clean.splitlines():
        line = line.strip()
        if not line:
            continue
        for prefix in ("🎬", "📺", "Nomi:", "Nom:", "Title:"):
            if line.lower().startswith(prefix.lower()):
                candidate = line[len(prefix):].strip(" :-")
                if candidate:
                    line = candidate
                    break
        return line if len(line) <= 45 else line[:42].rstrip() + "..."
    return f"Kod #{code}"


def _extract_labeled_value(lines: list[str], labels: tuple[str, ...]) -> str | None:
    for line in lines:
        low = line.lower()
        for lbl in labels:
            if lbl in low:
                after = line.split(":", 1)[1].strip() if ":" in line else line.replace(lbl, "").strip()
                if after:
                    return after
    return None


def parse_info_metadata(info: str, code: str = "") -> dict:
    """Matnli tavsifdan nom, yil, janr, til, davlat va reytingni ajratib oladi."""
    clean = unescape(_HTML_TAG_RE.sub("", info or ""))
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    title = extract_title(info, code)

    year = None
    year_line = _extract_labeled_value(lines, ("yil", "yili", "year", "📅"))
    m_year = _YEAR_RE.search(year_line or clean)
    if m_year:
        year = int(m_year.group(1))

    genres = _extract_labeled_value(lines, ("janr", "genre", "🎭"))
    language = _extract_labeled_value(lines, ("til", "tili", "lang", "🌐"))
    country = _extract_labeled_value(lines, ("davlat", "mamlakat", "country", "🌍"))

    rating_imdb = None
    m_rat = _RATING_RE.search(clean)
    if m_rat:
        val = float(m_rat.group(1))
        if 0 < val <= 10.0:
            rating_imdb = val

    duration_min = None
    m_dur = _DURATION_RE.search(clean)
    if m_dur:
        duration_min = int(m_dur.group(1))

    return {
        "title": title,
        "year": year,
        "genres": genres,
        "country": country,
        "language": language,
        "rating_imdb": rating_imdb,
        "duration_min": duration_min,
    }


_CYR_MAP = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "",
    "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
})


def normalize_search_text(text: str) -> str:
    """Lotin va kirill yozuvlarini yagona shaklga keltiradi (qidiruv uchun)."""
    s = (text or "").casefold().translate(_CYR_MAP)
    for ch in ("'", "’", "ʻ", "`", "ʼ", "-"):
        s = s.replace(ch, "")
    return " ".join(s.split())


def format_card_badges(item: dict, rating_stats: dict | None = None) -> str:
    """Kino yoki serial kartochkasi ostiga ixcham zamonaviy meta-qator qo'shadi."""
    parts = []
    if item.get("year"):
        parts.append(f"📅 {item['year']}")
    if item.get("genres"):
        parts.append(f"🎭 {escape(str(item['genres'])[:35])}")
    if item.get("language"):
        parts.append(f"🌐 {escape(str(item['language'])[:20])}")
    if item.get("rating_imdb"):
        parts.append(f"IMDb {item['rating_imdb']}")
    if rating_stats and rating_stats.get("count", 0) > 0:
        parts.append(f"⭐ {rating_stats['avg']:.1f}/5 ({rating_stats['count']})")
    views = item.get("views", 0)
    if views:
        parts.append(f"👁 {views}")
    if not parts:
        return ""
    return "\n\n" + " • ".join(parts)
