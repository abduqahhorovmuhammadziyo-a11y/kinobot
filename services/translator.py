"""TMDB kino/serial nomlari, tavsiflari va davlatlarini o'zbek tiliga (lotin) avtomatik tarjima qilish servisi."""

import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from config import GEMINI_API_KEY, GEMINI_MODEL

GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1/interactions"
GOOGLE_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"

_CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁўқғҳЎҚҒҲ]")
_UZ_MARKERS_RE = re.compile(
    r"(?:o['‘’ʻ`]|g['‘’ʻ`]|\b(?:va|bilan|uchun|haqida|uning|ular|lekin|ammo|qaysi|yangi|hayot|dunyo|oilaviy)\b)",
    re.IGNORECASE,
)

# TMDB ISO-3166-1 davlat kodlari -> o'zbekcha nomlar
_COUNTRY_UZ_MAP = {
    "US": "AQSH",
    "GB": "Buyuk Britaniya",
    "UK": "Buyuk Britaniya",
    "CA": "Kanada",
    "AU": "Avstraliya",
    "NZ": "Yangi Zelandiya",
    "RU": "Rossiya",
    "UZ": "O'zbekiston",
    "KZ": "Qozog'iston",
    "KG": "Qirg'iziston",
    "TJ": "Tojikiston",
    "TM": "Turkmaniston",
    "AZ": "Ozarbayjon",
    "TR": "Turkiya",
    "KR": "Janubiy Koreya",
    "KP": "Shimoliy Koreya",
    "JP": "Yaponiya",
    "CN": "Xitoy",
    "HK": "Gonkong",
    "TW": "Tayvan",
    "IN": "Hindiston",
    "PK": "Pokiston",
    "IR": "Eron",
    "AE": "BAA",
    "SA": "Saudiya Arabistoni",
    "EG": "Misr",
    "FR": "Fransiya",
    "DE": "Germaniya",
    "IT": "Italiya",
    "ES": "Ispaniya",
    "PT": "Portugaliya",
    "NL": "Niderlandiya",
    "BE": "Belgiya",
    "CH": "Shveysariya",
    "AT": "Avstriya",
    "SE": "Shvetsiya",
    "NO": "Norvegiya",
    "DK": "Daniya",
    "FI": "Finlyandiya",
    "PL": "Polsha",
    "CZ": "Chexiya",
    "HU": "Vengriya",
    "RO": "Ruminiya",
    "UA": "Ukraina",
    "BY": "Belarus",
    "GE": "Gruziya",
    "AM": "Armaniston",
    "IE": "Irlandiya",
    "GR": "Gretsiya",
    "BR": "Braziliya",
    "MX": "Meksika",
    "AR": "Argentina",
    "CO": "Kolumbiya",
    "CL": "Chili",
    "ZA": "JAR",
    "TH": "Tailand",
    "VN": "Vyetnam",
    "ID": "Indoneziya",
    "MY": "Malayziya",
    "PH": "Filippin",
    "SG": "Singapur",
}


def translate_country_name(country: dict | str) -> str:
    """TMDB production_countries elementini o'zbekcha davlat nomiga aylantiradi."""
    if isinstance(country, dict):
        code = (country.get("iso_3166_1") or "").strip().upper()
        name = (country.get("name") or "").strip()
        if code in _COUNTRY_UZ_MAP:
            return _COUNTRY_UZ_MAP[code]
        return name
    raw = (country or "").strip()
    if len(raw) == 2 and raw.upper() in _COUNTRY_UZ_MAP:
        return _COUNTRY_UZ_MAP[raw.upper()]
    return raw


def is_probably_uzbek(text: str) -> bool:
    """Matn allaqachon o'zbekcha (lotin yozuvida) ekanini taxminiy tekshiradi."""
    s = (text or "").strip()
    if not s:
        return False
    if _CYRILLIC_RE.search(s):
        return False
    return bool(_UZ_MARKERS_RE.search(s))


def _http_post_json(url: str, payload: dict, headers: dict, timeout: int = 18) -> dict | None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "User-Agent": "UzFilmBot/2.0", **headers}
    req = Request(url, data=body, headers=req_headers, method="POST")
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_get_json(url: str, timeout: int = 12):
    req = Request(url, headers={"User-Agent": "UzFilmBot/2.0", "Accept": "application/json"})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _extract_gemini_text(response_data: dict | None) -> str:
    """Interactions API v1 javobidagi oxirgi model_output matnini ajratib oladi."""
    if not isinstance(response_data, dict):
        return ""
    # Agar kelajakda yoki SDK-uslubidagi wrapper bo'lsa ham xavfsiz tekshiramiz
    if isinstance(response_data.get("output_text"), str):
        return response_data["output_text"].strip()
    steps = response_data.get("steps") or []
    parts: list[str] = []
    for step in reversed(steps):
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for item in step.get("content") or []:
            if isinstance(item, dict) and item.get("type") == "text" and item.get("text"):
                parts.append(item["text"])
        if parts:
            break
    return "".join(parts).strip()


def build_gemini_translation_payload(title: str, overview: str, model: str) -> dict:
    """Gemini Interactions API v1 uchun strukturali JSON tarjima so'rovini tuzadi."""
    prompt = (
        "Quyidagi kino/serial nomi va tavsifini tabiiy, chiroyli va tushunarli "
        "o'zbek tiliga (faqat lotin yozuvida) tarjima qil.\n"
        "Qoidalar:\n"
        "- Kino nomi O'zbekistonda ommabop bo'lsa shu nomini ishlat (masalan: Spider-Man -> O'rgimchak odam), "
        "aks holda chiroyli o'zbekcha tarjima yoki brend nomini saqla.\n"
        "- Tavsifni qisqa va ravon saqla (2–4 gap), spoyler qo'shma.\n"
        "- Faqat JSON qaytar.\n\n"
        f"Title: {title}\n"
        f"Overview: {overview}"
    )
    return {
        "model": model or GEMINI_MODEL or "gemini-3.5-flash-lite",
        "input": prompt,
        "store": False,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "overview": {"type": "string"},
                },
                "required": ["title", "overview"],
            },
        },
    }


def _parse_gemini_json(raw_text: str) -> dict | None:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return None
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not m:
            return None
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    if not isinstance(parsed, dict):
        return None
    return parsed


def translate_with_gemini(title: str, overview: str,
                          api_key: str = "", model: str = "") -> dict | None:
    """Gemini Interactions REST API orqali nom va tavsifni bir so'rovda o'zbekchaga o'giradi."""
    key = (api_key or GEMINI_API_KEY or "").strip()
    if not key:
        return None
    payload = build_gemini_translation_payload(title, overview, model=model or GEMINI_MODEL)
    try:
        data = _http_post_json(
            GEMINI_INTERACTIONS_URL,
            payload,
            headers={"x-goog-api-key": key},
            timeout=18,
        )
    except Exception:
        return None
    raw_text = _extract_gemini_text(data)
    parsed = _parse_gemini_json(raw_text)
    if not parsed:
        return None
    tr_title = (parsed.get("title") or "").strip()
    tr_overview = (parsed.get("overview") or "").strip()
    if not tr_title and not tr_overview:
        return None
    return {
        "title": tr_title or title,
        "overview": tr_overview if overview else "",
    }


def translate_with_google(text: str, target_lang: str = "uz", source_lang: str = "auto") -> str | None:
    """Kalitsiz bepul Google Translate endpoint orqali matnni tarjima qiladi."""
    clean = (text or "").strip()
    if not clean:
        return ""
    sl = (source_lang or "auto").split("-", 1)[0].lower() or "auto"
    params = urlencode({
        "client": "gtx",
        "sl": sl,
        "tl": target_lang,
        "dt": "t",
        "q": clean[:2000],
    })
    try:
        data = _http_get_json(f"{GOOGLE_TRANSLATE_URL}?{params}", timeout=12)
    except Exception:
        return None
    if not isinstance(data, list) or not data or not isinstance(data[0], list):
        return None
    chunks = [seg[0] for seg in data[0] if isinstance(seg, list) and seg and isinstance(seg[0], str)]
    result = "".join(chunks).strip()
    return result or None


def translate_movie_text_to_uz(title: str, overview: str, source_lang: str = "auto",
                               has_uz_title: bool = False, has_uz_overview: bool = False,
                               gemini_api_key: str | None = None,
                               gemini_model: str | None = None) -> dict:
    """Kino nomi va tavsifini o'zbek tiliga (lotin) tarjima qiladi.

    Ustuvorlik:
    1. Agar TMDB da allaqachon o'zbekcha bo'lsa — tegmaydi.
    2. GEMINI_API_KEY bor bo'lsa — Gemini Interactions API bilan tabiiy tarjima.
    3. Aks holda yoki xato yuz bersa — kalitsiz Google Translate zaxirasi.
    """
    orig_title = (title or "").strip()
    orig_overview = (overview or "").strip()

    need_title = bool(orig_title) and not has_uz_title and not is_probably_uzbek(orig_title)
    need_overview = bool(orig_overview) and not has_uz_overview and not is_probably_uzbek(orig_overview)

    if not need_title and not need_overview:
        return {"title": orig_title, "overview": orig_overview, "provider": "uz_native"}

    key = GEMINI_API_KEY if gemini_api_key is None else gemini_api_key.strip()
    model = GEMINI_MODEL if gemini_model is None else gemini_model.strip()

    # 1) Gemini AI (sifatli, tabiiy o'zbekcha)
    if key:
        gem = translate_with_gemini(
            orig_title if need_title else orig_title,
            orig_overview if need_overview else "",
            api_key=key,
            model=model,
        )
        if gem:
            final_title = gem["title"] if need_title else orig_title
            final_overview = gem["overview"] if need_overview else orig_overview
            if (not need_title or final_title) and (not need_overview or final_overview):
                return {"title": final_title, "overview": final_overview, "provider": "gemini"}

    # 2) Google Translate zaxira (API kalitsiz)
    out_title = orig_title
    out_overview = orig_overview
    translated_any = False

    if need_title:
        gt_title = translate_with_google(orig_title, target_lang="uz", source_lang=source_lang)
        if gt_title:
            out_title = gt_title
            translated_any = True

    if need_overview:
        gt_overview = translate_with_google(orig_overview, target_lang="uz", source_lang=source_lang)
        if gt_overview:
            out_overview = gt_overview
            translated_any = True

    return {
        "title": out_title,
        "overview": out_overview,
        "provider": "google" if translated_any else "none",
    }


def build_gemini_query_en_payload(query: str, model: str) -> dict:
    """Kino/serial nomini TMDB qidiruvi uchun rasmiy inglizcha nomiga o'giruvchi Gemini so'rovi."""
    prompt = (
        "Quyidagi kino yoki serial nomini (o'zbek, rus yoki boshqa tilda yozilgan bo'lishi mumkin) "
        "TMDB da qidirish uchun eng aniq rasmiy INGLIZCHA nomiga tarjima qil.\n"
        "Qoidalar:\n"
        "- Masalan: \"O'rgimchak odam\" -> \"Spider-Man\", \"Uyda yolg'iz\" -> \"Home Alone\", "
        "\"Qora ritsar\" -> \"The Dark Knight\", \"Muqaddima\" -> \"Inception\", \"Yulduzlararo\" -> \"Interstellar\".\n"
        "- Agar nom allaqachon inglizcha bo'lsa, o'zini qaytar.\n"
        "- Yil raqamini yozma, faqat sof nomni qaytar.\n"
        "- Faqat JSON qaytar.\n\n"
        f"Query: {query}"
    )
    return {
        "model": model or GEMINI_MODEL or "gemini-3.5-flash-lite",
        "input": prompt,
        "store": False,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": {
                "type": "object",
                "properties": {
                    "english_title": {"type": "string"},
                },
                "required": ["english_title"],
            },
        },
    }


def _clean_translated_query(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip().strip('"\'«»`').strip()
    s = re.sub(r"\s+", " ", s)
    return s or None


def translate_query_to_en(query: str,
                          gemini_api_key: str | None = None,
                          gemini_model: str | None = None) -> str | None:
    """O'zbekcha/ruscha kino qidiruv nomini TMDB uchun to'g'ridan-to'g'ri inglizchaga tarjima qiladi.

    Ustuvorlik:
    1. GEMINI_API_KEY bor bo'lsa — rasmiy inglizcha film nomini qaytaradi.
    2. Aks holda yoki xato bo'lsa — kalitsiz Google Translate (sl=auto -> tl=en).
    """
    clean = (query or "").strip()
    if not clean:
        return None

    key = GEMINI_API_KEY if gemini_api_key is None else gemini_api_key.strip()
    model = GEMINI_MODEL if gemini_model is None else gemini_model.strip()

    if key:
        payload = build_gemini_query_en_payload(clean, model=model)
        try:
            data = _http_post_json(
                GEMINI_INTERACTIONS_URL,
                payload,
                headers={"x-goog-api-key": key},
                timeout=12,
            )
            parsed = _parse_gemini_json(_extract_gemini_text(data))
            if parsed:
                en_title = _clean_translated_query(parsed.get("english_title"))
                if en_title:
                    return en_title
        except Exception:
            pass

    gt = translate_with_google(clean, target_lang="en", source_lang="auto")
    return _clean_translated_query(gt)
