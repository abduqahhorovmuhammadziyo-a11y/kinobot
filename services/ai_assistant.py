"""UZFILM AI-Rejim servisi: Gemini Interactions API v1 (matn, rasm/kadr, ovoz, tahlil, viral post)."""

import base64
from html import escape

from config import GEMINI_API_KEY, GEMINI_MODEL
from services.metadata import strip_html
from services.translator import (
    GEMINI_INTERACTIONS_URL,
    _extract_gemini_text,
    _http_post_json,
    _parse_gemini_json,
)


def is_ai_configured(api_key: str | None = None) -> bool:
    key = GEMINI_API_KEY if api_key is None else api_key
    return bool((key or "").strip())


def _call_gemini_json(
    input_payload,
    schema: dict,
    api_key: str | None = None,
    model: str | None = None,
    timeout: int = 25,
) -> dict | None:
    key = (GEMINI_API_KEY if api_key is None else api_key).strip()
    if not key:
        return None
    eff_model = (GEMINI_MODEL if model is None else model).strip() or "gemini-3.5-flash-lite"
    payload = {
        "model": eff_model,
        "input": input_payload,
        "store": False,
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema,
        },
    }
    try:
        data = _http_post_json(
            GEMINI_INTERACTIONS_URL,
            payload,
            headers={"x-goog-api-key": key},
            timeout=timeout,
        )
    except Exception:
        return None
    raw_text = _extract_gemini_text(data)
    return _parse_gemini_json(raw_text)


def format_catalog_for_prompt(catalog: list[dict], max_items: int = 90) -> str:
    """Bazadagi kinolar ro'yxatini Gemini uchun ixcham matnga aylantiradi."""
    lines: list[str] = []
    for item in (catalog or [])[:max_items]:
        parts = [f"[{item['code']}] {item.get('title', '')}"]
        kind_tag = "Serial" if item.get("kind") == "series" else "Kino"
        parts.append(f"({kind_tag})")
        if item.get("year"):
            parts.append(str(item["year"]))
        if item.get("genres"):
            parts.append(str(item["genres"]))
        if item.get("duration_min"):
            parts.append(f"{item['duration_min']}daq")
        if item.get("rating_imdb"):
            parts.append(f"IMDb {item['rating_imdb']}")
        if item.get("language"):
            parts.append(str(item["language"]))
        if item.get("premium_level", 0) > 0:
            parts.append("PREMIUM")
        summary = (item.get("summary") or "").strip()
        line = " | ".join(parts)
        if summary:
            line += f" — {summary[:120]}"
        lines.append(line)
    return "\n".join(lines)


def _sanitize_recommendations(raw_recs, valid_codes: set[str], max_count: int = 3) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    if not isinstance(raw_recs, list):
        return out
    for r in raw_recs:
        if not isinstance(r, dict):
            continue
        code = str(r.get("code") or "").strip()
        reason = str(r.get("reason") or "").strip()[:180]
        if code and code in valid_codes and code not in seen:
            seen.add(code)
            out.append({"code": code, "reason": reason})
        if len(out) >= max_count:
            break
    return out


def _sanitize_titles(raw_titles, max_count: int = 4) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    if not isinstance(raw_titles, list):
        return out
    for t in raw_titles:
        s = str(t or "").strip()
        if s and len(s) >= 2 and s.casefold() not in seen:
            seen.add(s.casefold())
            out.append(s[:80])
        if len(out) >= max_count:
            break
    return out


_RECOMMEND_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "detected_titles": {
            "type": "array",
            "items": {"type": "string"},
        },
        "recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["code", "reason"],
            },
        },
        "suggest_order": {"type": "boolean"},
    },
    "required": ["reply", "detected_titles", "recommendations", "suggest_order"],
}

_VOICE_RECOMMEND_SCHEMA = {
    "type": "object",
    "properties": {
        "transcript": {"type": "string"},
        "reply": {"type": "string"},
        "detected_titles": {
            "type": "array",
            "items": {"type": "string"},
        },
        "recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["code", "reason"],
            },
        },
        "suggest_order": {"type": "boolean"},
    },
    "required": ["transcript", "reply", "detected_titles", "recommendations", "suggest_order"],
}

_IMAGE_ID_SCHEMA = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "title_uz": {"type": "string"},
        "title_en": {"type": "string"},
        "year": {"type": "integer"},
        "confidence": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["found", "title_uz", "title_en", "year", "confidence", "summary"],
}

_ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "why_watch": {"type": "string"},
        "best_for": {"type": "string"},
        "mood": {"type": "string"},
        "family_note": {"type": "string"},
    },
    "required": ["why_watch", "best_for", "mood", "family_note"],
}

_VIRAL_POST_SCHEMA = {
    "type": "object",
    "properties": {
        "post_text": {"type": "string"},
        "reels_script": {"type": "string"},
        "hashtags": {"type": "string"},
    },
    "required": ["post_text", "reels_script", "hashtags"],
}


def _recommender_prompt(user_query: str, catalog_text: str, is_voice: bool = False) -> str:
    extra = (
        "Avval ovozli xabarni aniq matnga o'gir (transcript maydoniga yoz), "
        "so'ng uning mazmuni bo'yicha quyidagi qoidalarga amal qil.\n"
        if is_voice
        else f"Foydalanuvchi so'rovi: {user_query.strip()}\n\n"
    )
    return (
        "Sen UZFILM kinobotining aqlli, samimiy va bilimdon AI kino-maslahatchisisan. "
        "Javobingni faqat o'zbek tilida (lotin yozuvida), qisqa va yoqimli qilib yoz.\n\n"
        f"{extra}"
        "Vazifang:\n"
        "1. Agar foydalanuvchi kino nomini eslolmay, syujetini tasvirlagan bo'lsa — "
        "ehtimoliy asl kino/serial nomlarini (inglizcha va o'zbekcha) `detected_titles` ga yoz.\n"
        "2. Quyidagi BAZADAGI mavjud kinolar orasidan eng mos 1–3 tasini `recommendations` ga tanla. "
        "FAQAT ro'yxatdagi aniq `code` larni ishlat, aslo o'zingdan kod to'qib chiqarma!\n"
        "3. Har bir tavsiyaning `reason` qismida nega aynan bu kino mosligini 1 qisqa gapda tushuntir.\n"
        "4. Agar bazada mos kino umuman topilmasa, `recommendations` bo'sh bo'lsin va `suggest_order = true` qil.\n\n"
        "MAVJUD BAZA:\n"
        f"{catalog_text or '(hozircha baza bo‘sh)'}"
    )


def recommend_from_query(
    user_query: str,
    catalog: list[dict],
    api_key: str | None = None,
    model: str | None = None,
) -> dict | None:
    """Erkin o'zbekcha/ruscha/inglizcha so'rov yoki syujet bo'yicha kino tavsiya qiladi."""
    clean_q = (user_query or "").strip()
    if not clean_q:
        return None
    valid_codes = {str(item["code"]) for item in catalog or []}
    prompt = _recommender_prompt(clean_q, format_catalog_for_prompt(catalog))
    parsed = _call_gemini_json(prompt, _RECOMMEND_SCHEMA, api_key=api_key, model=model, timeout=25)
    if not parsed:
        return None
    return {
        "reply": str(parsed.get("reply") or "").strip()[:500],
        "detected_titles": _sanitize_titles(parsed.get("detected_titles")),
        "recommendations": _sanitize_recommendations(parsed.get("recommendations"), valid_codes),
        "suggest_order": bool(parsed.get("suggest_order")),
    }


def recommend_from_voice(
    audio_bytes: bytes,
    catalog: list[dict],
    mime_type: str = "audio/ogg",
    api_key: str | None = None,
    model: str | None = None,
) -> dict | None:
    """Ovozli xabarni tinglab, transkripsiya + mos kino tavsiyalarini bir so'rovda qaytaradi."""
    if not audio_bytes:
        return None
    valid_codes = {str(item["code"]) for item in catalog or []}
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    prompt = _recommender_prompt("", format_catalog_for_prompt(catalog), is_voice=True)
    input_blocks = [
        {"type": "text", "text": prompt},
        {"type": "audio", "data": b64, "mime_type": mime_type or "audio/ogg"},
    ]
    parsed = _call_gemini_json(input_blocks, _VOICE_RECOMMEND_SCHEMA, api_key=api_key, model=model, timeout=30)
    if not parsed:
        return None
    return {
        "transcript": str(parsed.get("transcript") or "").strip()[:400],
        "reply": str(parsed.get("reply") or "").strip()[:500],
        "detected_titles": _sanitize_titles(parsed.get("detected_titles")),
        "recommendations": _sanitize_recommendations(parsed.get("recommendations"), valid_codes),
        "suggest_order": bool(parsed.get("suggest_order")),
    }


def identify_movie_from_image(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    user_note: str = "",
    api_key: str | None = None,
    model: str | None = None,
) -> dict | None:
    """Kino kadri, skrinshot yoki posteridan film/serial nomini aniqlaydi."""
    if not image_bytes:
        return None
    b64 = base64.b64encode(image_bytes).decode("ascii")
    note_block = f"\nFoydalanuvchi izohi: {user_note.strip()}" if (user_note or "").strip() else ""
    prompt = (
        "Bu rasmdagi kino yoki serialni (kadr, poster, TikTok/Reels skrinshot) aniqlashga harakat qil. "
        "Faqat o'zbek tilida (lotin) qisqa `summary` yoz.\n"
        "- `title_en`: rasmiy inglizcha nomi (yoki asl nomi).\n"
        "- `title_uz`: O'zbekistonda mashhur o'zbekcha nomi.\n"
        "- `year`: chiqqan yili (bilmasang 0).\n"
        "- `confidence`: 'yuqori', 'o‘rtacha' yoki 'past'.\n"
        "- Agar bu umuman kino/serial bo'lmasa yoki aniqlab bo'lmasa, `found: false` qaytar."
        f"{note_block}"
    )
    input_blocks = [
        {"type": "text", "text": prompt},
        {"type": "image", "data": b64, "mime_type": mime_type or "image/jpeg"},
    ]
    parsed = _call_gemini_json(input_blocks, _IMAGE_ID_SCHEMA, api_key=api_key, model=model, timeout=28)
    if not parsed:
        return None
    year_val = parsed.get("year")
    try:
        year = int(year_val) if year_val and int(year_val) > 1900 else None
    except (TypeError, ValueError):
        year = None
    return {
        "found": bool(parsed.get("found")),
        "title_uz": str(parsed.get("title_uz") or "").strip()[:100],
        "title_en": str(parsed.get("title_en") or "").strip()[:100],
        "year": year,
        "confidence": str(parsed.get("confidence") or "").strip()[:20],
        "summary": str(parsed.get("summary") or "").strip()[:300],
    }


def analyze_movie_spoiler_free(
    item: dict,
    api_key: str | None = None,
    model: str | None = None,
) -> dict | None:
    """Kino/serial haqida spoylersiz qiziqarli 10 soniyalik AI tahlil beradi."""
    if not item:
        return None
    info_plain = strip_html(item.get("info") or "")[:600]
    prompt = (
        "Quyidagi kino/serial haqida o'zbek tilida (lotin yozuvida) qiziqarli, SPOYLERSIZ, "
        "juda qisqa tahlil yoz.\n"
        "- `why_watch`: Nega ko'rish kerak? (1–2 qisqa gap)\n"
        "- `best_for`: Kimlarga ko'proq yoqadi? (1 gap)\n"
        "- `mood`: Kayfiyati qanday? (masalan: 'Hayajonli, ta'sirli, o'ylantiradigan')\n"
        "- `family_note`: Oila bilan ko'rsa bo'ladimi? (1 qisqa jumla)\n\n"
        f"Nomi: {item.get('title')}\n"
        f"Yili: {item.get('year') or '-'}\n"
        f"Janri: {item.get('genres') or '-'}\n"
        f"Reyting: {item.get('rating_imdb') or '-'}\n"
        f"Tavsif: {info_plain}"
    )
    parsed = _call_gemini_json(prompt, _ANALYSIS_SCHEMA, api_key=api_key, model=model, timeout=20)
    if not parsed:
        return None
    return {
        "why_watch": str(parsed.get("why_watch") or "").strip()[:300],
        "best_for": str(parsed.get("best_for") or "").strip()[:200],
        "mood": str(parsed.get("mood") or "").strip()[:120],
        "family_note": str(parsed.get("family_note") or "").strip()[:180],
    }


def generate_viral_post(
    item: dict,
    code: str,
    bot_username: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> dict | None:
    """Admin uchun Telegram kanal posti + 20 soniyalik Reels/Shorts ssenariy yaratadi."""
    if not item:
        return None
    info_plain = strip_html(item.get("info") or "")[:600]
    bot_tag = f"@{bot_username.lstrip('@')}" if bot_username else "@uzfilm_bot"
    prompt = (
        "Sen Telegram kinokanal va Instagram Reels bo'yicha zo'r SMM kopirayterisan. "
        "Quyidagi kino uchun o'zbek tilida (lotin yozuvida), odamni qiziqtiradigan va spoylersiz "
        "viral kontent tayyorla.\n"
        "1. `post_text`: Telegram kanal uchun tayyor qisqa hook-post (2–4 qator + emojilar + "
        f"oxirida `Kino kodi: {code}` va `{bot_tag}`).\n"
        "2. `reels_script`: Instagram Reels / YouTube Shorts uchun 20 soniyalik ovozli ssenariy "
        "(1-jumla kuchli hook, 2–3-jumla intriga, oxiri kodga chaqiruv).\n"
        "3. `hashtags`: 5–7 ta o'zbekcha/inglizcha mos xeshteg (#kino #premyera ...).\n\n"
        f"Nomi: {item.get('title')}\n"
        f"Yili: {item.get('year') or '-'}\n"
        f"Janri: {item.get('genres') or '-'}\n"
        f"Reyting: {item.get('rating_imdb') or '-'}\n"
        f"Tavsif: {info_plain}"
    )
    parsed = _call_gemini_json(prompt, _VIRAL_POST_SCHEMA, api_key=api_key, model=model, timeout=22)
    if not parsed:
        return None
    return {
        "post_text": str(parsed.get("post_text") or "").strip()[:800],
        "reels_script": str(parsed.get("reels_script") or "").strip()[:800],
        "hashtags": str(parsed.get("hashtags") or "").strip()[:200],
    }


def format_analysis_html(title: str, data: dict) -> str:
    return (
        f"🤖 <b>AI Tahlil: {escape(title)}</b>\n\n"
        f"✨ <b>Nega ko'rish kerak:</b>\n{escape(data['why_watch'])}\n\n"
        f"🎯 <b>Kimlarga mos:</b> {escape(data['best_for'])}\n"
        f"🎭 <b>Kayfiyati:</b> {escape(data['mood'])}\n"
        f"👨‍👩‍👧 <b>Oila bilan:</b> {escape(data['family_note'])}\n\n"
        "<i>Spoylersiz qisqa tahlil</i>"
    )
