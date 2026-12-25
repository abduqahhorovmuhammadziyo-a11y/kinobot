"""UZFILM 52 — Google SEO uchun optimallashtirilgan ommaviy SSR (Server-Side Rendered) kino katalogi.

Har bir kino va serial alohida toza URL, Open Graph, Schema.org JSON-LD (Movie/TVSeries, Breadcrumb,
FAQPage), YouTube treyler va Telegram bot deep-link tugmasi bilan chiqadi.
"""

from html import escape
import json
import re
from urllib.parse import quote, urlencode

from aiohttp import web

import config
import db
from services.metadata import GENRE_CHOICES, YEAR_CHOICES, strip_html

_CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "",
    "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}
_YT_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?.*?v=|embed/|shorts/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
_SLUG_BAD_RE = re.compile(r"[^a-z0-9]+")
_PAGE_SIZE = 24

_GENRE_MAP = {k: lbl for k, lbl in GENRE_CHOICES if k != "all"}
_YEAR_MAP = {k: lbl for k, lbl in YEAR_CHOICES if k != "all"}

_CSS = """
:root{
  --bg:#090d16;--bg2:#0f1626;--card:#141d31;--line:#22304d;
  --txt:#eef2ff;--muted:#98a8c9;--gold:#f5c451;--gold2:#ffd875;
  --accent:#3b82f6;--radius:14px;--max:1200px;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:radial-gradient(circle at top,#141d35 0%,var(--bg) 42%);color:var(--txt);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Inter,Arial,sans-serif;line-height:1.55}
a{color:inherit;text-decoration:none}
img{max-width:100%;display:block}
.wrap{max-width:var(--max);margin:0 auto;padding:0 16px}
.hdr{position:sticky;top:0;z-index:40;background:rgba(9,13,22,.9);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.hdr-in{display:flex;align-items:center;gap:14px;padding:12px 0;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;font-weight:800;font-size:1.25rem;letter-spacing:.4px;color:var(--gold)}
.brand-badge{background:linear-gradient(135deg,var(--gold),#d99b1e);color:#111;padding:3px 9px;border-radius:8px;font-size:.92rem;font-weight:900}
.nav{display:flex;gap:8px;align-items:center}
.nav a{padding:7px 12px;border-radius:10px;color:var(--muted);font-weight:600;font-size:.92rem;transition:.15s}
.nav a:hover,.nav a.act{color:var(--txt);background:var(--card)}
.srch{margin-left:auto;display:flex;gap:6px;flex:1;max-width:340px;min-width:200px}
.srch input{flex:1;min-width:0;padding:9px 12px;border-radius:10px;border:1px solid var(--line);background:var(--bg2);color:var(--txt);font-size:.94rem;outline:none}
.srch input:focus{border-color:var(--gold)}
.srch button{padding:9px 14px;border-radius:10px;border:0;background:var(--gold);color:#111;font-weight:800;cursor:pointer}
.btn-bot{display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:12px 20px;border-radius:12px;background:linear-gradient(135deg,var(--gold),#e0a426);color:#10141f;font-weight:800;font-size:1rem;box-shadow:0 8px 24px rgba(245,196,81,.25);transition:.15s}
.btn-bot:hover{transform:translateY(-1px);background:linear-gradient(135deg,var(--gold2),var(--gold))}
.btn-sec{display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:11px 18px;border-radius:12px;background:var(--card);border:1px solid var(--line);color:var(--txt);font-weight:700;font-size:.95rem;transition:.15s}
.btn-sec:hover{border-color:var(--gold);color:var(--gold)}
.hero{padding:36px 0 22px;text-align:center}
.hero h1{margin:0 0 10px;font-size:clamp(1.65rem,4vw,2.6rem);line-height:1.2}
.hero p{margin:0 auto 20px;max-width:680px;color:var(--muted);font-size:1.02rem}
.hero-stats{display:flex;justify-content:center;gap:18px;flex-wrap:wrap;margin-top:16px;color:var(--muted);font-size:.92rem}
.hero-stats strong{color:var(--gold)}
.pills{display:flex;gap:8px;overflow-x:auto;padding:10px 0 18px;scrollbar-width:thin}
.pill{white-space:nowrap;padding:7px 14px;border-radius:999px;background:var(--card);border:1px solid var(--line);color:var(--muted);font-size:.88rem;font-weight:600;transition:.15s}
.pill:hover,.pill.act{border-color:var(--gold);color:#111;background:var(--gold)}
.sec-head{display:flex;align-items:center;justify-content:space-between;margin:24px 0 14px;gap:10px;flex-wrap:wrap}
.sec-head h2{margin:0;font-size:1.3rem}
.sec-head a{color:var(--gold);font-size:.92rem;font-weight:700}
.sort-bar{display:flex;gap:8px;flex-wrap:wrap}
.sort-bar a{padding:5px 12px;border-radius:8px;background:var(--card);border:1px solid var(--line);color:var(--muted);font-size:.85rem;font-weight:600}
.sort-bar a.act{border-color:var(--gold);color:var(--gold)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden;display:flex;flex-direction:column;transition:.18s}
.card:hover{transform:translateY(-3px);border-color:var(--gold);box-shadow:0 12px 30px rgba(0,0,0,.35)}
.poster{position:relative;aspect-ratio:2/3;background:#0d1322;overflow:hidden}
.poster img{width:100%;height:100%;object-fit:cover}
.badge{position:absolute;top:8px;padding:3px 7px;border-radius:7px;font-size:.74rem;font-weight:800;backdrop-filter:blur(6px)}
.b-rate{right:8px;background:rgba(10,14,24,.82);color:var(--gold)}
.b-vip{left:8px;background:rgba(245,196,81,.92);color:#111}
.b-kind{left:8px;bottom:8px;top:auto;background:rgba(10,14,24,.8);color:#e2e8f0;font-weight:700}
.c-body{padding:10px 11px 12px;display:flex;flex-direction:column;gap:4px;flex:1}
.c-title{font-weight:700;font-size:.94rem;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.c-meta{color:var(--muted);font-size:.8rem;margin-top:auto}
.pager{display:flex;justify-content:center;align-items:center;gap:10px;margin:28px 0 12px;flex-wrap:wrap}
.pager a,.pager span{padding:8px 14px;border-radius:10px;background:var(--card);border:1px solid var(--line);font-weight:700;font-size:.9rem}
.pager span.cur{background:var(--gold);color:#111;border-color:var(--gold)}
.detail-hero{position:relative;margin-top:18px;border-radius:18px;overflow:hidden;border:1px solid var(--line);background:var(--bg2)}
.detail-bg{position:absolute;inset:0;background-size:cover;background-position:center;filter:blur(18px) brightness(.32);transform:scale(1.08)}
.detail-grid{position:relative;display:grid;grid-template-columns:280px 1fr;gap:26px;padding:26px}
.detail-poster{border-radius:14px;overflow:hidden;border:1px solid rgba(255,255,255,.12);box-shadow:0 16px 40px rgba(0,0,0,.5);aspect-ratio:2/3;background:#0d1322}
.detail-poster img{width:100%;height:100%;object-fit:cover}
.crumbs{font-size:.85rem;color:var(--muted);margin:14px 0 0;display:flex;flex-wrap:wrap;gap:6px}
.crumbs a:hover{color:var(--gold)}
.detail-title{margin:0 0 8px;font-size:clamp(1.5rem,3.4vw,2.3rem);line-height:1.18}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 16px}
.chip{padding:4px 10px;border-radius:8px;background:rgba(255,255,255,.08);font-size:.85rem;font-weight:600}
.chip.gold{background:rgba(245,196,81,.18);color:var(--gold)}
.meta-list{display:grid;grid-template-columns:max-content 1fr;gap:6px 14px;margin:14px 0;font-size:.93rem}
.meta-list dt{color:var(--muted);font-weight:600}
.meta-list dd{margin:0}
.cta-row{display:flex;flex-wrap:wrap;gap:10px;margin:20px 0 8px}
.box{margin-top:22px;background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:20px}
.box h2{margin:0 0 12px;font-size:1.18rem}
.desc{color:#dbe4f7;white-space:pre-line;font-size:.98rem;margin:0}
.trailer-wrap{position:relative;padding-bottom:56.25%;height:0;border-radius:12px;overflow:hidden;background:#000}
.trailer-wrap iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
.faq details{border-top:1px solid var(--line);padding:12px 0}
.faq details:first-of-type{border-top:0;padding-top:0}
.faq summary{cursor:pointer;font-weight:700;color:var(--txt)}
.faq p{margin:8px 0 0;color:var(--muted);font-size:.94rem}
.ep-list{display:flex;flex-wrap:wrap;gap:8px}
.ep-btn{padding:7px 12px;border-radius:9px;background:var(--bg2);border:1px solid var(--line);font-size:.86rem;font-weight:700}
.ep-btn:hover{border-color:var(--gold);color:var(--gold)}
.rev{border-top:1px solid var(--line);padding:10px 0}
.rev:first-of-type{border-top:0}
.rev-meta{font-size:.82rem;color:var(--gold);margin-bottom:3px}
.empty{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:34px;text-align:center;color:var(--muted)}
.ftr{margin-top:46px;border-top:1px solid var(--line);padding:24px 0 34px;color:var(--muted);font-size:.88rem}
.ftr-in{display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap;align-items:center}
@media(max-width:740px){
  .hdr-in{gap:10px}
  .srch{order:3;max-width:none;width:100%;margin-left:0}
  .detail-grid{grid-template-columns:1fr;padding:18px;gap:18px}
  .detail-poster{max-width:240px;margin:0 auto;width:100%}
  .grid{grid-template-columns:repeat(auto-fill,minmax(145px,1fr));gap:12px}
}
"""


def slugify(text: str) -> str:
    raw = (text or "").casefold()
    raw = "".join(_CYR_TO_LAT.get(ch, ch) for ch in raw)
    for ch in ("'", "’", "ʻ", "`", "ʼ"):
        raw = raw.replace(ch, "")
    raw = _SLUG_BAD_RE.sub("-", raw).strip("-")
    return raw[:72] or "kino"


def item_path(kind: str, code: str, title: str, year: int | None = None) -> str:
    prefix = "kino" if kind == "movie" else "serial"
    base_title = f"{title} {year}" if year and str(year) not in (title or "") else (title or "")
    slug = slugify(base_title)
    return f"/{prefix}/{code}-{slug}"


def _base_url(request: web.Request) -> str:
    configured = (config.SITE_URL or "").strip().rstrip("/")
    if configured.startswith(("http://", "https://")):
        return configured
    scheme = request.headers.get("X-Forwarded-Proto", request.scheme or "http").split(",")[0].strip()
    host = request.headers.get("X-Forwarded-Host", request.host or "localhost").split(",")[0].strip()
    return f"{scheme}://{host}".rstrip("/")


def _site_name() -> str:
    return (config.SITE_NAME or "UZFILM 52").strip()


def _bot_link(request: web.Request, start_arg: str = "") -> str:
    bot_user = (request.app.get("bot_username") or "").lstrip("@")
    if not bot_user:
        return ""
    if start_arg:
        return f"https://t.me/{bot_user}?start={quote(start_arg)}"
    return f"https://t.me/{bot_user}"


def youtube_embed_url(url: str | None) -> str | None:
    if not url:
        return None
    m = _YT_ID_RE.search(url)
    if not m:
        return None
    return f"https://www.youtube-nocookie.com/embed/{m.group(1)}"


def _clean_description(raw_info: str, title: str) -> str:
    plain = strip_html(raw_info or "")
    lines = []
    for ln in plain.splitlines():
        s = ln.strip()
        if not s:
            continue
        low = s.casefold()
        if low.startswith(("🔢 kino kodi:", "🤖 bot:", "bot:")):
            continue
        lines.append(s)
    text = "\n".join(lines).strip()
    return text or f"{title} — o'zbek tilidagi kino va seriallar katalogida."


def _meta_description(text: str, limit: int = 160) -> str:
    single = re.sub(r"\s+", " ", text or "").strip()
    if len(single) <= limit:
        return single
    cut = single[: limit - 1].rsplit(" ", 1)[0].strip()
    return (cut or single[: limit - 1]).rstrip(".,;:") + "…"


def _json_ld(data: dict | list) -> str:
    dumped = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/ld+json">{dumped}</script>'


def _render_card(item: dict) -> str:
    kind = item["kind"]
    code = str(item["code"])
    title = item.get("title") or f"Kod #{code}"
    year = item.get("year")
    href = item_path(kind, code, title, year)
    rating = item.get("rating_imdb")
    views = item.get("views") or 0
    is_vip = (item.get("premium_level", 0) or 0) > 0
    kind_label = "Kino" if kind == "movie" else "Serial"
    meta_parts = []
    if year:
        meta_parts.append(str(year))
    meta_parts.append(f"#{code}")
    if views:
        meta_parts.append(f"👁 {views}")
    return (
        f'<a class="card" href="{escape(href)}">'
        f'  <div class="poster">'
        f'    <img src="/api/poster/{escape(kind)}/{escape(code)}" alt="{escape(title)}" loading="lazy" decoding="async" />'
        + (f'<span class="badge b-vip">💎 VIP</span>' if is_vip else "")
        + (f'<span class="badge b-rate">⭐ {rating}</span>' if rating else "")
        + f'<span class="badge b-kind">{kind_label}</span>'
        f'  </div>'
        f'  <div class="c-body">'
        f'    <div class="c-title">{escape(title)}</div>'
        f'    <div class="c-meta">{escape(" • ".join(meta_parts))}</div>'
        f'  </div>'
        f'</a>'
    )


def _render_pills(active_genre: str = "", active_year: str = "") -> str:
    items = [
        f'<a class="pill{" act" if not active_genre and not active_year else ""}" href="/">🔥 Hammasi</a>'
    ]
    for key, label in GENRE_CHOICES:
        if key == "all":
            continue
        act = " act" if key == active_genre else ""
        items.append(f'<a class="pill{act}" href="/janr/{escape(key)}">{escape(label)}</a>')
    for key, label in YEAR_CHOICES:
        if key == "all":
            continue
        act = " act" if key == active_year else ""
        items.append(f'<a class="pill{act}" href="/yil/{escape(key)}">{escape(label)}</a>')
    return f'<div class="pills">{"".join(items)}</div>'


def _layout(
    request: web.Request,
    title: str,
    description: str,
    body_html: str,
    canonical_path: str = "/",
    og_image: str = "",
    og_type: str = "website",
    robots: str = "index, follow",
    json_ld_blocks: list[dict] | None = None,
    nav_active: str = "home",
    search_query: str = "",
    tg_webapp_redirect: bool = False,
) -> web.Response:
    site_name = _site_name()
    base = _base_url(request)
    canonical = f"{base}{canonical_path}"
    full_title = title if site_name.casefold() in title.casefold() else f"{title} — {site_name}"
    meta_desc = _meta_description(description)
    og_img = og_image or ""
    if og_img and og_img.startswith("/"):
        og_img = f"{base}{og_img}"
    bot_url = _bot_link(request)
    bot_user = (request.app.get("bot_username") or "").lstrip("@")

    ld_html = "".join(_json_ld(b) for b in (json_ld_blocks or []))
    og_img_tags = (
        f'<meta property="og:image" content="{escape(og_img)}">'
        f'<meta name="twitter:image" content="{escape(og_img)}">'
        if og_img else ""
    )
    gsv = (config.GOOGLE_SITE_VERIFICATION or "").strip()
    gsv_tag = f'<meta name="google-site-verification" content="{escape(gsv)}">' if gsv else ""
    tg_script = (
        '<script src="https://telegram.org/js/telegram-web-app.js"></script>'
        '<script>(function(){try{var t=window.Telegram&&window.Telegram.WebApp;'
        'if(t&&t.initData){location.replace("/app");}}catch(e){}})();</script>'
        if tg_webapp_redirect else ""
    )

    bot_nav = f'<a href="{escape(bot_url)}" target="_blank" rel="noopener">🤖 Telegram bot</a>' if bot_url else ""
    footer_bot = (
        f'<a class="btn-bot" href="{escape(bot_url)}" target="_blank" rel="noopener">'
        f'✈️ @{escape(bot_user)} ga o\'tish</a>'
        if bot_url else ""
    )

    html = (
        '<!DOCTYPE html><html lang="uz"><head>'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(full_title)}</title>'
        f'<meta name="description" content="{escape(meta_desc)}">'
        f'<meta name="robots" content="{escape(robots)}">'
        f'{gsv_tag}'
        f'<link rel="canonical" href="{escape(canonical)}">'
        f'<meta property="og:site_name" content="{escape(site_name)}">'
        f'<meta property="og:title" content="{escape(full_title)}">'
        f'<meta property="og:description" content="{escape(meta_desc)}">'
        f'<meta property="og:url" content="{escape(canonical)}">'
        f'<meta property="og:type" content="{escape(og_type)}">'
        f'<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:title" content="{escape(full_title)}">'
        f'<meta name="twitter:description" content="{escape(meta_desc)}">'
        f'{og_img_tags}'
        f'<style>{_CSS}</style>'
        f'{ld_html}'
        f'{tg_script}'
        '</head><body>'
        '<header class="hdr"><div class="wrap hdr-in">'
        f'  <a class="brand" href="/"><span class="brand-badge">52</span><span>{escape(site_name)}</span></a>'
        '  <nav class="nav">'
        f'    <a class="{"act" if nav_active == "home" else ""}" href="/">Bosh sahifa</a>'
        f'    <a class="{"act" if nav_active == "movies" else ""}" href="/kinolar">Kinolar</a>'
        f'    <a class="{"act" if nav_active == "series" else ""}" href="/seriallar">Seriallar</a>'
        f'    {bot_nav}'
        '  </nav>'
        '  <form class="srch" action="/qidiruv" method="get">'
        f'    <input type="search" name="q" value="{escape(search_query)}" placeholder="Kino nomi yoki kodi..." aria-label="Qidirish">'
        '    <button type="submit">Qidirish</button>'
        '  </form>'
        '</div></header>'
        f'<main class="wrap">{body_html}</main>'
        '<footer class="ftr"><div class="wrap ftr-in">'
        f'  <div><strong>{escape(site_name)}</strong> — o\'zbek tilidagi kinolar va seriallar katalogi.<br>'
        '  <small>Saytda faqat kino ma\'lumotlari va rasmiy treylerlar joylangan. Barcha kinolarni Telegram botimizda tomosha qilishingiz mumkin.</small></div>'
        f'  <div>{footer_bot}</div>'
        '</div></footer>'
        '</body></html>'
    )
    return web.Response(text=html, content_type="text/html", charset="utf-8")


def _pagination_html(base_path: str, page: int, total: int, extra_query: dict | None = None) -> str:
    total_pages = max(1, (total + _PAGE_SIZE - 1) // _PAGE_SIZE)
    if total_pages <= 1:
        return ""

    def _href(p: int) -> str:
        params = dict(extra_query or {})
        if p > 1:
            params["page"] = str(p)
        qs = f"?{urlencode(params)}" if params else ""
        return f"{base_path}{qs}"

    parts = ['<div class="pager">']
    if page > 1:
        parts.append(f'<a href="{escape(_href(page - 1))}">⬅️ Oldingi</a>')
    start_p = max(1, page - 2)
    end_p = min(total_pages, page + 2)
    for p in range(start_p, end_p + 1):
        if p == page:
            parts.append(f'<span class="cur">{p}</span>')
        else:
            parts.append(f'<a href="{escape(_href(p))}">{p}</a>')
    if page < total_pages:
        parts.append(f'<a href="{escape(_href(page + 1))}">Keyingi ➡️</a>')
    parts.append('</div>')
    return "".join(parts)


async def site_home(request: web.Request) -> web.Response:
    site_name = _site_name()
    base = _base_url(request)
    try:
        page = max(1, int(request.query.get("page", "1") or 1))
    except ValueError:
        page = 1
    sort = request.query.get("sort", "latest")
    if sort not in ("latest", "top", "rating"):
        sort = "latest"

    total_movies = db.count_movies()
    total_series = db.count_series()
    data = db.filter_content(kind="all", sort=sort, limit=_PAGE_SIZE, offset=(page - 1) * _PAGE_SIZE)
    items = data["items"]
    total = data["total"]

    top_items = []
    if page == 1 and sort == "latest":
        top_items = db.get_top_content(limit=6, offset=0)["items"]

    bot_url = _bot_link(request)
    cta_btn = (
        f'<a class="btn-bot" href="{escape(bot_url)}" target="_blank" rel="noopener">▶️ Telegram botda ko\'rish</a>'
        if bot_url else ""
    )
    hero_html = (
        '<section class="hero">'
        f'  <h1>{escape(site_name)} — O\'zbek tilidagi kinolar va seriallar</h1>'
        '  <p>Eng yangi premyeralar, treylerlar, reytinglar va tavsiflar. Istalgan filmni kod bo\'yicha '
        'Telegram botimizda 720p va 1080p HD sifatda tomosha qiling.</p>'
        f'  <div>{cta_btn}</div>'
        f'  <div class="hero-stats"><span>🎬 <strong>{total_movies}</strong> kino</span>'
        f'  <span>📺 <strong>{total_series}</strong> serial</span>'
        '  <span>⚡ Har kuni yangi qo\'shiladi</span></div>'
        '</section>'
    )
    top_html = ""
    if top_items:
        top_html = (
            '<div class="sec-head"><h2>🔥 Eng mashhur kinolar</h2><a href="/?sort=top">Barchasi →</a></div>'
            f'<div class="grid">{"".join(_render_card(it) for it in top_items)}</div>'
        )

    sort_links = (
        '<div class="sort-bar">'
        f'<a class="{"act" if sort == "latest" else ""}" href="/?sort=latest">🆕 Yangi</a>'
        f'<a class="{"act" if sort == "top" else ""}" href="/?sort=top">🔥 Mashhur</a>'
        f'<a class="{"act" if sort == "rating" else ""}" href="/?sort=rating">⭐ Reyting</a>'
        '</div>'
    )
    grid_html = (
        f'<div class="grid">{"".join(_render_card(it) for it in items)}</div>'
        if items else '<div class="empty">Hozircha katalogda kinolar yo\'q. Tez orada qo\'shiladi!</div>'
    )
    body = (
        (hero_html if page == 1 else "")
        + _render_pills()
        + top_html
        + f'<div class="sec-head"><h2>{"🆕 Yangi qo\'shilganlar" if sort == "latest" else ("🔥 Eng ko\'p ko\'rilgan" if sort == "top" else "⭐ Yuqori reytingli")}</h2>{sort_links}</div>'
        + grid_html
        + _pagination_html("/", page, total, {"sort": sort} if sort != "latest" else None)
    )

    website_ld = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": site_name,
        "url": base + "/",
        "potentialAction": {
            "@type": "SearchAction",
            "target": f"{base}/qidiruv?q={{search_term_string}}",
            "query-input": "required name=search_term_string",
        },
    }
    return _layout(
        request,
        title=f"{site_name} — O'zbek tilida kinolar va seriallar katalogi",
        description=config.SITE_DESCRIPTION,
        body_html=body,
        canonical_path="/" if page == 1 and sort == "latest" else f"/?page={page}",
        json_ld_blocks=[website_ld],
        nav_active="home",
        tg_webapp_redirect=True,
    )


async def _render_listing(
    request: web.Request,
    heading: str,
    seo_title: str,
    seo_desc: str,
    canonical_base: str,
    kind: str = "all",
    genre: str = "all",
    year_bucket: str = "all",
    nav_active: str = "movies",
) -> web.Response:
    try:
        page = max(1, int(request.query.get("page", "1") or 1))
    except ValueError:
        page = 1
    sort = request.query.get("sort", "latest")
    if sort not in ("latest", "top", "rating"):
        sort = "latest"

    data = db.filter_content(
        kind=kind,
        genre=genre,
        year_bucket=year_bucket,
        sort=sort,
        limit=_PAGE_SIZE,
        offset=(page - 1) * _PAGE_SIZE,
    )
    items, total = data["items"], data["total"]
    sort_links = (
        '<div class="sort-bar">'
        f'<a class="{"act" if sort == "latest" else ""}" href="{escape(canonical_base)}?sort=latest">🆕 Yangi</a>'
        f'<a class="{"act" if sort == "top" else ""}" href="{escape(canonical_base)}?sort=top">🔥 Mashhur</a>'
        f'<a class="{"act" if sort == "rating" else ""}" href="{escape(canonical_base)}?sort=rating">⭐ Reyting</a>'
        '</div>'
    )
    grid = (
        f'<div class="grid">{"".join(_render_card(it) for it in items)}</div>'
        if items else '<div class="empty">Bu bo\'limda hozircha kontent topilmadi.</div>'
    )
    body = (
        f'<div class="crumbs"><a href="/">Bosh sahifa</a> <span>›</span> <span>{escape(heading)}</span></div>'
        + _render_pills(active_genre=genre if genre != "all" else "", active_year=year_bucket if year_bucket != "all" else "")
        + f'<div class="sec-head"><h1>{escape(heading)} ({total})</h1>{sort_links}</div>'
        + grid
        + _pagination_html(canonical_base, page, total, {"sort": sort} if sort != "latest" else None)
    )
    return _layout(
        request,
        title=seo_title,
        description=seo_desc,
        body_html=body,
        canonical_path=canonical_base if page == 1 else f"{canonical_base}?page={page}",
        nav_active=nav_active,
    )


async def site_movies(request: web.Request) -> web.Response:
    return await _render_listing(
        request,
        heading="🎬 Barcha kinolar",
        seo_title=f"O'zbek tilidagi kinolar — {_site_name()}",
        seo_desc=f"{_site_name()} da eng yangi va sara kinolarni o'zbek tilida toping: treyler, reyting va HD ko'rish.",
        canonical_base="/kinolar",
        kind="movie",
        nav_active="movies",
    )


async def site_series(request: web.Request) -> web.Response:
    return await _render_listing(
        request,
        heading="📺 Barcha seriallar",
        seo_title=f"O'zbek tilidagi seriallar — {_site_name()}",
        seo_desc=f"{_site_name()} da mashhur seriallar, barcha mavsum va qismlar o'zbek tilida.",
        canonical_base="/seriallar",
        kind="series",
        nav_active="series",
    )


async def site_genre(request: web.Request) -> web.Response:
    genre = request.match_info["genre"].strip().lower()
    if genre not in _GENRE_MAP:
        raise web.HTTPNotFound(text="Janr topilmadi")
    label = _GENRE_MAP[genre]
    plain_label = re.sub(r"^[^\w]+", "", label).strip() or genre.capitalize()
    return await _render_listing(
        request,
        heading=f"{label} kinolar",
        seo_title=f"{plain_label} kinolar o'zbek tilida — {_site_name()}",
        seo_desc=f"Eng yaxshi {plain_label.lower()} janridagi kinolar va seriallar o'zbek tilida — {_site_name()}.",
        canonical_base=f"/janr/{genre}",
        genre=genre,
        nav_active="movies",
    )


async def site_year(request: web.Request) -> web.Response:
    bucket = request.match_info["bucket"].strip().lower()
    if bucket not in _YEAR_MAP:
        raise web.HTTPNotFound(text="Yil bo'limi topilmadi")
    label = _YEAR_MAP[bucket]
    plain_label = re.sub(r"^[^\w]+", "", label).strip() or bucket
    return await _render_listing(
        request,
        heading=f"{label} kinolar",
        seo_title=f"{plain_label} yil kinolari o'zbek tilida — {_site_name()}",
        seo_desc=f"{plain_label} chiqqan eng sara kinolar va seriallar o'zbek tilida — {_site_name()}.",
        canonical_base=f"/yil/{bucket}",
        year_bucket=bucket,
        nav_active="movies",
    )


async def site_search(request: web.Request) -> web.Response:
    q = (request.query.get("q") or "").strip()
    results = db.search_content(q, limit=48) if len(q) >= 1 else []
    grid = (
        f'<div class="grid">{"".join(_render_card(it) for it in results)}</div>'
        if results
        else (
            f'<div class="empty">«{escape(q)}» bo\'yicha hech narsa topilmadi. Boshqa nom yoki kino kodini sinab ko\'ring.</div>'
            if q else '<div class="empty">Qidirish uchun kino nomi yoki kodini yozing.</div>'
        )
    )
    body = (
        f'<div class="crumbs"><a href="/">Bosh sahifa</a> <span>›</span> <span>Qidiruv</span></div>'
        + _render_pills()
        + f'<div class="sec-head"><h1>🔍 Qidiruv: {escape(q or "...")} ({len(results)})</h1></div>'
        + grid
    )
    return _layout(
        request,
        title=f"Qidiruv: {q}" if q else "Qidiruv",
        description=f"{_site_name()} katalogida kino va seriallarni qidirish.",
        body_html=body,
        canonical_path="/qidiruv",
        robots="noindex, follow",
        nav_active="",
        search_query=q,
    )


async def _site_detail(request: web.Request, kind: str) -> web.Response:
    raw_slug = request.match_info["slug"].strip()
    code = raw_slug.split("-", 1)[0].strip()
    if not code:
        raise web.HTTPNotFound()
    item = db.get_movie(code) if kind == "movie" else db.get_series(code)
    if not item:
        raise web.HTTPNotFound(text="Kino topilmadi")

    title = item.get("title") or f"Kod #{code}"
    year = item.get("year")
    canonical_path = item_path(kind, code, title, year)
    # Eski yoki qisqa URL kelganda canonical manzilga 301 yo'naltiramiz (SEO)
    if request.path != canonical_path:
        raise web.HTTPMovedPermanently(location=canonical_path)

    site_name = _site_name()
    base = _base_url(request)
    full_url = f"{base}{canonical_path}"
    desc_text = _clean_description(item.get("info") or "", title)
    r_stats = db.get_rating_stats(kind, code)
    similar = db.get_similar_content(kind, code, limit=6)
    reviews = db.get_reviews(kind, code, limit=8)
    kind_label = "Kino" if kind == "movie" else "Serial"
    parent_path = "/kinolar" if kind == "movie" else "/seriallar"
    parent_label = "Kinolar" if kind == "movie" else "Seriallar"

    watch_url = _bot_link(request, code)
    trailer_bot_url = _bot_link(request, f"tr_{code}") if item.get("trailer_video_file_id") else ""
    share_url = f"https://t.me/share/url?url={quote(full_url)}&text={quote(f'🎬 {title} — {site_name} (Kod: {code})')}"
    yt_embed = youtube_embed_url(item.get("trailer_url"))
    poster_url = f"/api/poster/{kind}/{code}"
    bg_style = f"background-image:url('{escape(item['backdrop_url'])}')" if item.get("backdrop_url") else f"background-image:url('{poster_url}')"

    chips = []
    if year:
        chips.append(f'<span class="chip">{year}</span>')
    if item.get("rating_imdb"):
        chips.append(f'<span class="chip gold">⭐ IMDb {item["rating_imdb"]}</span>')
    if r_stats.get("count", 0) > 0:
        chips.append(f'<span class="chip gold">❤️ {r_stats["avg"]:.1f}/5 ({r_stats["count"]})</span>')
    if item.get("duration_min"):
        chips.append(f'<span class="chip">⏱ {item["duration_min"]} daq</span>')
    if item.get("premium_level", 0) > 0:
        chips.append('<span class="chip gold">💎 Premium</span>')
    chips.append(f'<span class="chip">🔢 Kod: {escape(code)}</span>')

    meta_rows = []
    if item.get("genres"):
        meta_rows.append(("Janr", escape(str(item["genres"]))))
    if item.get("country"):
        meta_rows.append(("Davlat", escape(str(item["country"]))))
    if item.get("language"):
        meta_rows.append(("Til", escape(str(item["language"]))))
    if item.get("director"):
        meta_rows.append(("Rejissyor", escape(str(item["director"]))))
    if item.get("cast_names"):
        meta_rows.append(("Rollarda", escape(str(item["cast_names"]))))
    if kind == "series" and item.get("seasons_count"):
        meta_rows.append(("Mavsumlar", f"{item['seasons_count']} ta"))
    meta_rows.append(("Ko'rishlar", str(item.get("views") or 0)))
    meta_dl = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in meta_rows)

    cta_btns = []
    if watch_url:
        cta_btns.append(
            f'<a class="btn-bot" href="{escape(watch_url)}" target="_blank" rel="noopener">'
            f'▶️ Telegram botda ko\'rish (720p / 1080p)</a>'
        )
    if trailer_bot_url:
        cta_btns.append(
            f'<a class="btn-sec" href="{escape(trailer_bot_url)}" target="_blank" rel="noopener">'
            f'🎞 Qisqa treyler</a>'
        )
    cta_btns.append(f'<a class="btn-sec" href="{escape(share_url)}" target="_blank" rel="noopener">📤 Ulashish</a>')

    trailer_html = ""
    if yt_embed:
        trailer_html = (
            '<section class="box"><h2>▶️ Rasmiy treyler</h2>'
            f'<div class="trailer-wrap"><iframe src="{escape(yt_embed)}" title="{escape(title)} treyler" '
            'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" '
            'allowfullscreen loading="lazy"></iframe></div></section>'
        )

    episodes_html = ""
    if kind == "series":
        ep_parts = []
        for s in range(1, int(item.get("seasons_count") or 1) + 1):
            eps = db.get_episodes(code, s)
            if not eps:
                continue
            links = []
            for ep in eps:
                ep_num = ep["episode_number"]
                href = watch_url or "#"
                links.append(f'<a class="ep-btn" href="{escape(href)}" target="_blank" rel="noopener">{s}-m {ep_num}-qism</a>')
            ep_parts.append(f'<div style="margin-bottom:10px"><strong>{s}-mavsum:</strong></div><div class="ep-list" style="margin-bottom:14px">{"".join(links)}</div>')
        if ep_parts:
            episodes_html = f'<section class="box"><h2>📺 Mavsum va qismlar</h2>{"".join(ep_parts)}</section>'

    faq_items = [
        (
            f"«{title}» {kind_label.lower()}sining Telegram bot kodi necha?",
            f"«{title}» ni topish uchun Telegram botimizga {code} kodini yuborishingiz kifoya.",
        ),
        (
            f"«{title}» ni o'zbek tilida qayerdan ko'rish mumkin?",
            f"Yuqoridagi «Telegram botda ko'rish» tugmasini bosib, {site_name} botida 720p yoki 1080p HD sifatda tomosha qilishingiz mumkin.",
        ),
    ]
    faq_html = (
        '<section class="box faq"><h2>❓ Ko\'p beriladigan savollar</h2>'
        + "".join(f'<details open><summary>{escape(q)}</summary><p>{escape(a)}</p></details>' for q, a in faq_items)
        + '</section>'
    )

    reviews_html = ""
    if reviews:
        rev_cards = "".join(
            f'<div class="rev"><div class="rev-meta">⭐ {r.get("score", 5)}/5</div><div>{escape(str(r.get("review") or ""))}</div></div>'
            for r in reviews
        )
        reviews_html = f'<section class="box"><h2>💬 Tomoshabinlar fikri</h2>{rev_cards}</section>'

    sim_html = ""
    if similar:
        sim_html = (
            f'<div class="sec-head"><h2>🎭 O\'xshash {parent_label.lower()}</h2></div>'
            f'<div class="grid">{"".join(_render_card(it) for it in similar)}</div>'
        )

    body = (
        f'<div class="crumbs"><a href="/">Bosh sahifa</a> <span>›</span> '
        f'<a href="{parent_path}">{parent_label}</a> <span>›</span> '
        f'<span>{escape(title)}</span></div>'
        '<section class="detail-hero">'
        f'  <div class="detail-bg" style="{bg_style}"></div>'
        '  <div class="detail-grid">'
        f'    <div class="detail-poster"><img src="{poster_url}" alt="{escape(title)} poster"></div>'
        '    <div>'
        f'      <h1 class="detail-title">{escape(title)}{f" ({year})" if year else ""}</h1>'
        f'      <div class="chips">{"".join(chips)}</div>'
        f'      <dl class="meta-list">{meta_dl}</dl>'
        f'      <div class="cta-row">{"".join(cta_btns)}</div>'
        '    </div>'
        '  </div>'
        '</section>'
        f'<section class="box"><h2>📝 Tavsif</h2><p class="desc">{escape(desc_text)}</p></section>'
        + trailer_html
        + episodes_html
        + faq_html
        + reviews_html
        + sim_html
    )

    seo_title = f"{title}{f' ({year})' if year else ''} o'zbek tilida — {site_name}"
    seo_desc = f"{title}{f' ({year})' if year else ''} o'zbek tilida. {desc_text[:110]} Kodi: {code}."

    movie_ld: dict = {
        "@context": "https://schema.org",
        "@type": "Movie" if kind == "movie" else "TVSeries",
        "name": title,
        "url": full_url,
        "image": f"{base}{poster_url}",
        "description": _meta_description(desc_text, 220),
    }
    if year:
        movie_ld["datePublished"] = str(year)
    if item.get("genres"):
        movie_ld["genre"] = [g.strip() for g in str(item["genres"]).split(",") if g.strip()][:5]
    if item.get("director"):
        movie_ld["director"] = {"@type": "Person", "name": str(item["director"])}
    if item.get("rating_imdb"):
        movie_ld["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": item["rating_imdb"],
            "bestRating": 10,
            "ratingCount": max(1, int(r_stats.get("count") or 1)),
        }

    breadcrumb_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": site_name, "item": f"{base}/"},
            {"@type": "ListItem", "position": 2, "name": parent_label, "item": f"{base}{parent_path}"},
            {"@type": "ListItem", "position": 3, "name": title, "item": full_url},
        ],
    }
    faq_ld = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
            for q, a in faq_items
        ],
    }

    return _layout(
        request,
        title=seo_title,
        description=seo_desc,
        body_html=body,
        canonical_path=canonical_path,
        og_image=poster_url,
        og_type="video.movie" if kind == "movie" else "video.tv_show",
        json_ld_blocks=[movie_ld, breadcrumb_ld, faq_ld],
        nav_active="movies" if kind == "movie" else "series",
    )


async def site_movie_detail(request: web.Request) -> web.Response:
    return await _site_detail(request, "movie")


async def site_series_detail(request: web.Request) -> web.Response:
    return await _site_detail(request, "series")


async def site_sitemap(request: web.Request) -> web.Response:
    base = _base_url(request)
    urls: list[tuple[str, str, str, str]] = [
        (f"{base}/", "", "daily", "1.0"),
        (f"{base}/kinolar", "", "daily", "0.9"),
        (f"{base}/seriallar", "", "daily", "0.9"),
    ]
    for g in _GENRE_MAP:
        urls.append((f"{base}/janr/{g}", "", "weekly", "0.8"))
    for y in _YEAR_MAP:
        urls.append((f"{base}/yil/{y}", "", "weekly", "0.7"))

    for item in db.get_all_content_for_sitemap():
        loc = f"{base}{item_path(item['kind'], item['code'], item['title'], item.get('year'))}"
        lastmod = (item.get("added_date") or "")[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", lastmod):
            lastmod = ""
        urls.append((loc, lastmod, "weekly", "0.8"))

    chunks = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod, freq, prio in urls:
        lm_tag = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
        chunks.append(
            f"<url><loc>{escape(loc)}</loc>{lm_tag}<changefreq>{freq}</changefreq><priority>{prio}</priority></url>"
        )
    chunks.append("</urlset>")
    return web.Response(text="".join(chunks), content_type="application/xml", charset="utf-8")


async def site_robots(request: web.Request) -> web.Response:
    base = _base_url(request)
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /api/\n"
        "Disallow: /app\n"
        "Disallow: /qidiruv\n"
        f"\nSitemap: {base}/sitemap.xml\n"
    )
    return web.Response(text=body, content_type="text/plain", charset="utf-8")


def register_site_routes(app: web.Application):
    app.router.add_get("/", site_home)
    app.router.add_get("/kinolar", site_movies)
    app.router.add_get("/seriallar", site_series)
    app.router.add_get("/janr/{genre}", site_genre)
    app.router.add_get("/yil/{bucket}", site_year)
    app.router.add_get("/qidiruv", site_search)
    app.router.add_get("/kino/{slug}", site_movie_detail)
    app.router.add_get("/serial/{slug}", site_series_detail)
    app.router.add_get("/sitemap.xml", site_sitemap)
    app.router.add_get("/robots.txt", site_robots)
