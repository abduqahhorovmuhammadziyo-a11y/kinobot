"""Tez Forward → Avto-Import uchun video caption va fayl nomidan film nomini ajratish servisi."""

import re
from html import unescape

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_URL_RE = re.compile(r"(?:https?://\S+|t\.me/\S+|www\.\S+)", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"(?<![a-z0-9])[a-z0-9-]+\.(?:net|com|org|uz|ru|tv|me|info|cc|io|site|online|pro|film|kino)(?![a-z0-9])",
    re.IGNORECASE,
)
_MENTION_TAG_RE = re.compile(r"[@#]\w+")
_YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-3]\d)(?!\d)")
_BRACKETED_NOISE_RE = re.compile(r"[\[\(][^\]\)]*(?:\d{3,4}p|4k|uhd|fhd|full\s*hd|hdrip|web[\s\-]*dl|webrip|bluray|bdrip|brrip|dvdrip|camrip|x26[45]|h\.?26[45]|hevc|aac|ac3|dts|uzb?|o['‘’ʻ`]?zbek|rus|eng|asilmedia|uzmovi|tarjima|premyera|subtitr|dublyaj|kanal)[^\]\)]*[\]\)]", re.IGNORECASE)
_FILE_EXT_RE = re.compile(r"\.(?:mp4|mkv|avi|mov|webm|flv|m4v|wmv|ts|3gp)$", re.IGNORECASE)

_LABELED_TITLE_RE = re.compile(
    r"^\s*(?:[\W_]*)(?:kino\s+nomi|film\s+nomi|serial\s+nomi|nomi|nom|title|название)\s*[:\-–—]\s*(.+?)\s*$",
    re.IGNORECASE,
)

# Metadata qatorlari (bu qatorlardan film nomi olinmaydi)
_META_LINE_RE = re.compile(
    r"^\s*(?:[\W_]*)(?:yili?|year|janri?|genre|davlati?|mamlakat|country|tili?|lang(?:uage)?|"
    r"sifati?|quality|davomiyligi?|duration|vaqti|reytingi?|rating|imdb|kinopoisk|"
    r"rejissyor|director|rollarda|aktyorlar|cast|tavsif|sinopsis|izoh|qisqacha|"
    r"kanal(?:imiz)?|bizning\s+kanal|barcha\s+kinolar|kino\s+kodi|kod|bot|manzil|obuna|"
    r"yuklash|tomosha|saqlab|foydalanish|admin|reklama|hamkor)\s*[:\-–—]",
    re.IGNORECASE,
)

# Promo/kanal qatorlari (nom bo'lishi mumkin bo'lmagan qatorlar)
_PROMO_LINE_RE = re.compile(
    r"(?:obuna\s+bo['‘’ʻ`]?ling|bizga\s+qo['‘’ʻ`]?shiling|do['‘’ʻ`]?stlarga\s+ulashing|"
    r"tomosha\s+qilish\s+uchun|yuklab\s+olish|eng\s+yangi\s+kinolar|tarjima\s+kinolar\s+kanali|"
    r"batafsil\s+ma['‘’ʻ`]?lumot|rek\s+uchun|murojaat\s+uchun|t\.me/|asilmedia\b|uzmovi\b|"
    r"kinokor\b|sevimli\s+kino|filmchi\b)",
    re.IGNORECASE,
)

# Sifat, kodek, til va kanal shovqin so'zlari
_NOISE_WORD_RE = re.compile(
    r"\b(?:"
    r"2160p|1440p|1080p|720p|480p|360p|240p|4k|8k|uhd|fhd|full\s*hd|fullhd|hd|sd|"
    r"hdr10?|dolby\s*vision|web[\s\-]*dl|webdl|web[\s\-]*rip|webrip|blu[\s\-]*ray|bluray|"
    r"bdrip|bdremux|remux|brrip|dvdrip|dvdscr|hdrip|hdtv|camrip|hdcam|hdts|telesync|telecine|"
    r"x264|x265|h\.?264|h\.?265|hevc|avc|av1|xvid|divx|10bit|8bit|aac|ac3|eac3|dts|mp3|flac|"
    r"multi|dual|audio|sub|subs|subtitr|dub|dublyaj|mvo|dvo|avo|line|"
    r"uzb|uzbek|ozbek|o['‘’ʻ`]?zbek|rus|russian|eng|english|turk|hind|"
    r"tilida|tilda|tarjima|kino|film|premyera|premiera|yangi|eks?klyuziv|hd\s+sifatda|"
    r"asilmedia|uzmovi|movi|zortv|my5|sevimli|daxshat|ajoyib|zo['‘’ʻ`]?r|yaxshi|"
    r"sifat(?:da|i)?|versiya|original|extended|unrated|director['‘’ʻ`]?s\s+cut|repack|proper|"
    r"part\s*1\s*of\s*1"
    r")\b",
    re.IGNORECASE,
)

# O'zbek tilidagi "o'zbek tilida" kabi birikmalarni tozalash
_UZ_PHRASE_RE = re.compile(
    r"\b(?:o['‘’ʻ`]?zbek|uzbek|rus|ingliz|turk|hind|koreys)\s+(?:tilida|tilda|tarjima|dublyaj)\b"
    r"|\btarjima\s+kino(?:lar)?\b"
    r"|\bpremyera\s*!*"
    r"|\bпремьера\s*!*"
    r"|\bна\s+узбекском\b"
    r"|\bна\s+русском\b"
    r"|\bузбек\s+тилида\b"
    r"|\bўзбек\s+тилида\b",
    re.IGNORECASE,
)

# "1080p", "2021" kabi qismdan keyin boshlanadigan reliz dumini fayl nomidan kesib tashlash
_RELEASE_TAIL_RE = re.compile(
    r"\s+(?:2160p|1440p|1080p|720p|480p|360p|4k|uhd|fhd|fullhd|full\s*hd|"
    r"web[\s\-]*dl|webdl|web[\s\-]*rip|webrip|blu[\s\-]*ray|bluray|"
    r"bdrip|bdremux|remux|brrip|dvdrip|hdrip|hdtv|camrip|hdcam|hdts|"
    r"x264|x265|h264|h265|hevc|10bit|asilmedia|uzmovi|uzbek|ozbek|o['‘’ʻ`]?zbek\s+tilida)\b.*$",
    re.IGNORECASE,
)

_LEADING_DECOR_RE = re.compile(r"^[\s\W_]+", re.UNICODE)
_TRAILING_DECOR_RE = re.compile(r"[\s\-–—|:;.,/\\•·~✨🔥💥⭐️⭐🎬🎥📺🎞📽📀💿👉👇▶️🆕💎🎁❗️!]+$")
_CYRILLIC_RE = re.compile(r"[а-яА-ЯёЁўқғҳЎҚҒҲ]")
_UZ_HINT_RE = re.compile(
    r"(?:o['‘’ʻ`]|g['‘’ʻ`]|\b(?:va|bilan|uchun|haqida|uning|ular|odam|hayot|yangi|yolg['‘’ʻ`]?iz|qora|uyga|yo['‘’ʻ`]?l|dunyo|qasoskorlar)\b)",
    re.IGNORECASE,
)
_PURE_ASCII_TITLE_RE = re.compile(r"^[A-Za-z0-9\s:,'\"\-&!?.()]+$")


def _strip_html(text: str) -> str:
    return unescape(_HTML_TAG_RE.sub(" ", text or ""))


def _extract_year(text: str) -> int | None:
    years = [int(m.group(1)) for m in _YEAR_RE.finditer(text or "")]
    if not years:
        return None
    # Oxirgi mos yil odatda film yili bo'ladi (masalan "1917 (2019)" -> 2019)
    return years[-1]


def _pick_bilingual_title(text: str) -> str:
    """'Muqaddima / Inception' yoki 'Интерстеллар / Interstellar' ko'rinishida
    inglizcha qismini afzal ko'radi (TMDB da eng aniq qidiruv uchun)."""
    if " / " not in text:
        return text
    parts = [p.strip() for p in text.split(" / ") if p.strip()]
    if len(parts) != 2:
        return parts[0] if parts else text
    left, right = parts
    left_has_cyr = bool(_CYRILLIC_RE.search(left))
    left_has_uz = bool(_UZ_HINT_RE.search(left))
    right_ascii = bool(_PURE_ASCII_TITLE_RE.fullmatch(right)) and not _UZ_HINT_RE.search(right)
    if (left_has_cyr or left_has_uz) and right_ascii and len(right) >= 2:
        return right
    return left


def _clean_candidate_line(raw: str, cut_release_tail: bool = False) -> tuple[str, int | None]:
    """Bitta qator yoki fayl nomidan toza film nomi va yilini ajratib oladi."""
    s = _strip_html(raw).strip()
    if not s:
        return "", None

    year = _extract_year(s)
    # "Nomi: ..." prefiksini olib tashlaymiz
    m_lbl = _LABELED_TITLE_RE.match(s)
    if m_lbl:
        s = m_lbl.group(1).strip()

    s = _URL_RE.sub(" ", s)
    s = _DOMAIN_RE.sub(" ", s)
    s = _MENTION_TAG_RE.sub(" ", s)
    s = _BRACKETED_NOISE_RE.sub(" ", s)
    s = _UZ_PHRASE_RE.sub(" ", s)

    # Vertikal chiziqdan keyingi sifat/kanal qismlarini kesib tashlaymiz ("Avatar (2022) | 720p | UZ")
    if "|" in s:
        segments = [seg.strip() for seg in s.split("|") if seg.strip()]
        for seg in segments:
            cleaned_seg = _NOISE_WORD_RE.sub(" ", seg)
            cleaned_seg = re.sub(r"[\s\(\)\[\]{}\-–—.,]+", "", cleaned_seg)
            if cleaned_seg and any(ch.isalpha() for ch in cleaned_seg):
                s = seg
                break

    if cut_release_tail:
        s = _RELEASE_TAIL_RE.sub(" ", s)

    # Qavsdagi yil va yolg'iz qolgan yilni olib tashlaymiz (nomi sof bo'lishi uchun)
    if year is not None:
        # Agar butun nomning o'zi "1917" bo'lsa o'chirib yubormaymiz
        without_yr = re.sub(rf"\s*\(?{year}\)?\s*", " ", s).strip()
        if any(ch.isalnum() for ch in without_yr):
            s = without_yr

    s = _NOISE_WORD_RE.sub(" ", s)
    # Bo'sh qavslarni tozalash
    s = re.sub(r"\(\s*\)|\[\s*\]|\{\s*\}", " ", s)
    # Bir nechta bo'shliqni bittaga keltirish
    s = re.sub(r"\s+", " ", s).strip()
    s = _pick_bilingual_title(s)

    # Qo'shtirnoq va bosh/oxirgi bezak belgilarini olib tashlash
    s = s.strip(" \"'«»`„“”")
    s = _LEADING_DECOR_RE.sub("", s)
    s = _TRAILING_DECOR_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip(" \"'«»`-–—|:;,.")

    # Juda uzun matnni cheklaymiz (masalan tavsif qatori tasodifan tushib qolsa)
    if len(s) > 90:
        s = s[:90].rsplit(" ", 1)[0].strip()

    # Haqiqiy film nomi kamida 2 ta belgi va kamida 1 ta harf/raqamga ega bo'lishi kerak
    if len(s) < 2 or not any(ch.isalnum() for ch in s):
        return "", year
    return s, year


def extract_from_caption(caption: str | None) -> tuple[str, int | None]:
    """Telegram video caption matnidan eng mos film nomi va yilini ajratib oladi."""
    if not caption:
        return "", None
    plain = _strip_html(caption)
    lines = [ln.strip() for ln in plain.splitlines() if ln.strip()]
    if not lines:
        return "", None

    # Butun caption ichidagi yilni zaxira sifatida saqlaymiz (masalan 2-qatorda "Yili: 2021")
    fallback_year = None
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in ("yil", "year", "📅")):
            y = _extract_year(ln)
            if y:
                fallback_year = y
                break
    if fallback_year is None:
        # Faqat 1-3 qatordan yil izlaymiz (footerdagi kanal sanasini olmaslik uchun)
        fallback_year = _extract_year(" ".join(lines[:3]))

    # 1-ustuvorlik: "Nomi: ...", "Kino nomi: ...", "Title: ..." qatori
    for ln in lines:
        if _LABELED_TITLE_RE.match(ln):
            title, year = _clean_candidate_line(ln, cut_release_tail=False)
            if title:
                return title, year or fallback_year

    # 2-ustuvorlik: Birinchi ma'noli (meta/promo bo'lmagan) qator
    for ln in lines:
        if _META_LINE_RE.match(ln):
            continue
        stripped_core = _URL_RE.sub("", _DOMAIN_RE.sub("", _MENTION_TAG_RE.sub("", ln))).strip()
        if not any(ch.isalpha() for ch in stripped_core):
            continue
        if _PROMO_LINE_RE.search(stripped_core) and len(stripped_core) < 60:
            continue
        title, year = _clean_candidate_line(ln, cut_release_tail=False)
        if title:
            return title, year or fallback_year

    return "", fallback_year


def extract_from_filename(file_name: str | None) -> tuple[str, int | None]:
    """Video fayl nomidan film nomi va yilini ajratib oladi."""
    if not file_name:
        return "", None
    name = _FILE_EXT_RE.sub("", file_name.strip())
    # Avval URL, domen (masalan Asilmedia.net) va @mention larni nuqtalarni bo'shliqqa o'girishdan oldin tozalaymiz
    name = _URL_RE.sub(" ", name)
    name = _DOMAIN_RE.sub(" ", name)
    name = _MENTION_TAG_RE.sub(" ", name)
    # Nuqta, pastki chiziq va bir nechta bo'shliqlarni oddiy bo'shliqqa aylantiramiz
    name = name.replace("_", " ").replace(".", " ")
    name = re.sub(r"\s+", " ", name).strip()
    return _clean_candidate_line(name, cut_release_tail=True)


def parse_video_metadata(caption: str | None, file_name: str | None = None) -> dict:
    """Caption va fayl nomidan TMDB qidiruv so'rovi, toza nom va yilni qaytaradi.

    Qaytariladigan lug'at:
      - query: TMDB ga yuborish uchun so'rov (masalan: "Spider-Man 2002" yoki "O'rgimchak odam")
      - title: Sof nom (yilsiz)
      - year: Topilgan yil (int | None)
      - source: "caption" | "file_name" | "none"
    """
    cap_title, cap_year = extract_from_caption(caption)
    if cap_title:
        query = f"{cap_title} {cap_year}" if cap_year else cap_title
        return {"query": query, "title": cap_title, "year": cap_year, "source": "caption"}

    fn_title, fn_year = extract_from_filename(file_name)
    if fn_title:
        year = fn_year or cap_year
        query = f"{fn_title} {year}" if year else fn_title
        return {"query": query, "title": fn_title, "year": year, "source": "file_name"}

    return {"query": "", "title": "", "year": cap_year, "source": "none"}
