"""UZFILM Telegram Mini App (WebApp) uchun aiohttp backend va API serveri."""

import asyncio
from html import escape
import os
import time
from aiohttp import web

import config
import db
from database.engagement import _matches_token
from services.hooks import hooks
from services.metadata import format_card_badges, GENRE_CHOICES
from services.passport import generate_passport_png
from webapp.auth import verify_telegram_init_data
from webapp.site import register_site_routes

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
POSTER_CACHE: dict[str, bytes] = {}


def _is_premium(user_id: int) -> bool:
    return db.get_premium_tier(user_id) >= 1


def _box_limit(user_id: int) -> int:
    tier = db.get_premium_tier(user_id)
    return config.PREMIUM_BOX_LIMITS.get(tier, config.FREE_DAILY_BOX_LIMIT)


def _resolve_user(request: web.Request) -> dict | None:
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    if init_data and config.BOT_TOKEN:
        verified = verify_telegram_init_data(init_data, config.BOT_TOKEN)
        if not verified:
            return None
        uid = verified["user_id"]
        db.add_user(uid)
        u = verified["user"]
        full_name = " ".join(p for p in (u.get("first_name", ""), u.get("last_name", "")) if p).strip()
        return {"user_id": uid, "full_name": full_name or u.get("username") or f"User #{uid}", "is_demo": False}

    demo_id = int(request.app.get("demo_user_id") or config.WEBAPP_DEMO_USER_ID or 0)
    if demo_id > 0 and not init_data:
        db.add_user(demo_id)
        return {"user_id": demo_id, "full_name": "Demo Kinoman", "is_demo": True}
    return None


def _require_user(request: web.Request) -> dict:
    user = _resolve_user(request)
    if not user:
        raise web.HTTPUnauthorized(text='{"error":"unauthorized"}', content_type="application/json")
    return user


def _serialize_item(item: dict) -> dict:
    kind = item["kind"]
    code = item["code"]
    r_stats = db.get_rating_stats(kind, code)
    return {
        "kind": kind,
        "code": code,
        "title": item.get("title") or f"Kod #{code}",
        "premium": (item.get("premium_level", 0) or 0) > 0,
        "has_poster": bool(item.get("poster_file_id")),
        "year": item.get("year"),
        "genres": item.get("genres"),
        "language": item.get("language"),
        "rating_imdb": item.get("rating_imdb"),
        "user_rating": round(r_stats["avg"], 1) if r_stats["count"] else 0,
        "rating_count": r_stats["count"],
        "views": item.get("views", 0),
        "badges": format_card_badges(item, r_stats).strip(),
        "poster_url": f"/api/poster/{kind}/{code}",
    }


async def index_handler(_request: web.Request) -> web.Response:
    return web.FileResponse(os.path.join(STATIC_DIR, "index.html"))


async def _missing_sponsors_for_user(request: web.Request, user: dict, bypass_cache: bool = False) -> list[dict]:
    if user.get("is_demo") or not request.app.get("bot") or not hooks.get_missing_sponsors:
        return []
    try:
        return await hooks.get_missing_sponsors(user["user_id"], bypass_cache=bypass_cache)
    except Exception:
        return []


async def api_bootstrap(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    now = int(time.time())
    prem_info = db.get_premium_info(uid)
    prem_active = bool(prem_info and prem_info[0] > now)
    gp = db.get_user_game_profile(uid)
    st = db.get_user_profile_stats(uid)
    missing = await _missing_sponsors_for_user(request, user, bypass_cache=False)
    discount = db.get_active_discount(uid)
    pct = discount["percent"] if discount else 0

    plans = [
        {"days": 1, "name": "1 kunlik Sinov", "emoji": "⚡", "price": 0, "stars": 0, "tokens": config.TRIAL_DAY_TOKEN_COST},
    ] + [
        {
            "days": days,
            "name": p["name"],
            "emoji": p["emoji"],
            "price": db.calc_discounted_price(p["price"], pct, minimum=100) if pct else p["price"],
            "orig_price": p["price"],
            "stars": db.calc_discounted_price(p["stars"], pct, minimum=1) if pct else p["stars"],
            "orig_stars": p["stars"],
            "tokens": db.calc_discounted_price(p["tokens"], pct, minimum=1) if pct else p["tokens"],
            "orig_tokens": p["tokens"],
            "discount_percent": pct,
        }
        for days, p in config.PREMIUM_PLANS.items()
    ]

    return web.json_response({
        "user": {
            "id": uid,
            "full_name": user["full_name"],
            "is_demo": user["is_demo"],
            "premium_active": prem_active,
            "premium_expires_at": prem_info[0] if prem_active else None,
            "tokens": db.get_tokens(uid),
            "rank": gp,
            "stats": st,
            "active_discount": discount,
        },
        "bot_username": request.app.get("bot_username") or "",
        "card_number": config.CARD_NUMBER,
        "token_name": config.TOKEN_NAME,
        "plans": plans,
        "genres": [{"key": k, "label": lbl} for k, lbl in GENRE_CHOICES],
        "daily_quiz_limit": config.FREE_DAILY_QUIZ_LIMIT,
        "quiz_daily_token_limit": config.QUIZ_DAILY_TOKEN_LIMIT,
        "daily_game_token_cap": config.DAILY_GAME_TOKEN_CAP,
        "box_limit": _box_limit(uid),
        "subscription_ok": len(missing) == 0,
        "missing_sponsors": [{"id": sp["id"], "title": sp["title"], "url": sp["url"]} for sp in missing],
    })


async def api_check_subscription(request: web.Request) -> web.Response:
    user = _require_user(request)
    missing = await _missing_sponsors_for_user(request, user, bypass_cache=True)
    return web.json_response({
        "ok": len(missing) == 0,
        "missing_sponsors": [{"id": sp["id"], "title": sp["title"], "url": sp["url"]} for sp in missing],
    })


async def api_catalog(request: web.Request) -> web.Response:
    _require_user(request)
    q = (request.query.get("q") or "").strip()
    kind = request.query.get("kind", "all")
    sort = request.query.get("sort", "latest")
    genre = request.query.get("genre", "all")
    prem_only = request.query.get("premium") == "1"
    page = max(0, int(request.query.get("page", "0") or 0))
    limit = 12

    if q:
        raw_items = db.search_content(q, limit=60)
        if kind in ("movie", "series"):
            raw_items = [it for it in raw_items if it["kind"] == kind]
        if genre and genre != "all":
            raw_items = [it for it in raw_items if _matches_token(it.get("genres"), it.get("info", ""), genre)]
        if prem_only:
            raw_items = [it for it in raw_items if (it.get("premium_level", 0) or 0) > 0]
        total = len(raw_items)
        sliced = raw_items[page * limit:(page + 1) * limit]
    else:
        data = db.filter_content(
            kind=kind if kind in ("all", "movie", "series") else "all",
            genre=genre,
            sort=sort if sort in ("latest", "top", "rating") else "latest",
            limit=limit if not prem_only else 100000,
            offset=page * limit if not prem_only else 0,
        )
        raw_items = data["items"]
        if prem_only:
            raw_items = [it for it in raw_items if (it.get("premium_level", 0) or 0) > 0]
            total = len(raw_items)
            sliced = raw_items[page * limit:(page + 1) * limit]
        else:
            total = data["total"]
            sliced = raw_items

    return web.json_response({
        "items": [_serialize_item(it) for it in sliced],
        "total": total,
        "page": page,
        "has_more": (page + 1) * limit < total,
    })


async def api_item_detail(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    kind = request.match_info["kind"]
    code = request.match_info["code"]

    if kind == "movie":
        raw = db.get_movie(code)
    elif kind == "series":
        raw = db.get_series(code)
    else:
        raise web.HTTPNotFound()

    if not raw:
        raise web.HTTPNotFound(text='{"error":"not_found"}', content_type="application/json")

    raw["kind"] = kind
    r_stats = db.get_rating_stats(kind, code, user_id=uid)
    episodes_by_season = {}
    if kind == "series":
        for s in range(1, raw.get("seasons_count", 1) + 1):
            eps = db.get_episodes(code, s)
            if eps:
                episodes_by_season[str(s)] = [ep["episode_number"] for ep in eps]

    reviews = db.get_reviews(kind, code, limit=6)
    similar = [_serialize_item(it) for it in db.get_similar_content(kind, code, limit=4)]
    from services.metadata import strip_html
    desc = strip_html(raw.get("info", ""))

    return web.json_response({
        **_serialize_item(raw),
        "description": desc,
        "has_hd": bool(raw.get("hd_video_file_id")),
        "has_trailer": bool(raw.get("trailer_video_file_id")),
        "trailer_url": raw.get("trailer_url"),
        "tmdb_id": raw.get("tmdb_id"),
        "backdrop_url": raw.get("backdrop_url"),
        "cast_names": raw.get("cast_names"),
        "director": raw.get("director"),
        "imdb_id": raw.get("imdb_id"),
        "is_favorite": db.is_favorite(uid, kind, code),
        "user_score": r_stats["user_score"],
        "episodes": episodes_by_season,
        "reviews": reviews,
        "similar": similar,
    })


def _placeholder_poster_svg(title: str, code: str) -> bytes:
    safe_title = escape((title or f"#{code}")[:30])
    safe_code = escape(code)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600" viewBox="0 0 400 600">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#19223c"/><stop offset="100%" stop-color="#0b0f1b"/>'
        f'</linearGradient></defs>'
        f'<rect width="400" height="600" fill="url(#g)"/>'
        f'<circle cx="200" cy="235" r="62" fill="#f5c451" fill-opacity="0.16" stroke="#f5c451" stroke-width="2.5"/>'
        f'<polygon points="186,208 186,262 232,235" fill="#f5c451"/>'
        f'<text x="200" y="365" text-anchor="middle" fill="#ffffff" font-family="sans-serif" font-size="24" font-weight="bold">{safe_title}</text>'
        f'<text x="200" y="405" text-anchor="middle" fill="#8b9dc3" font-family="sans-serif" font-size="18">KOD #{safe_code}</text>'
        f'<text x="200" y="548" text-anchor="middle" fill="#f5c451" font-family="sans-serif" font-size="15" letter-spacing="3">UZFILM</text>'
        f'</svg>'
    )
    return svg.encode("utf-8")


async def api_poster(request: web.Request) -> web.Response:
    kind = request.match_info["kind"]
    code = request.match_info["code"]
    item = db.get_movie(code) if kind == "movie" else db.get_series(code)
    if not item:
        raise web.HTTPNotFound()

    file_id = item.get("poster_file_id")
    bot = request.app.get("bot")
    if file_id and bot:
        if file_id in POSTER_CACHE:
            return web.Response(
                body=POSTER_CACHE[file_id],
                content_type="image/jpeg",
                headers={"Cache-Control": "public, max-age=86400"},
            )
        try:
            tg_file = await bot.get_file(file_id)
            buf = await bot.download_file(tg_file.file_path)
            raw_bytes = buf.read()
            if len(POSTER_CACHE) >= 100:
                POSTER_CACHE.clear()
            POSTER_CACHE[file_id] = raw_bytes
            return web.Response(
                body=raw_bytes,
                content_type="image/jpeg",
                headers={"Cache-Control": "public, max-age=86400"},
            )
        except Exception:
            pass

    svg = _placeholder_poster_svg(item.get("title", ""), code)
    return web.Response(
        body=svg,
        content_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=3600"},
    )


async def api_favorite(request: web.Request) -> web.Response:
    user = _require_user(request)
    body = await request.json()
    kind = body.get("kind", "")
    code = str(body.get("code", ""))
    if kind not in ("movie", "series") or not code:
        raise web.HTTPBadRequest()
    added = db.toggle_favorite(user["user_id"], kind, code)
    return web.json_response({"is_favorite": added})


async def api_rate(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    body = await request.json()
    kind = body.get("kind", "")
    code = str(body.get("code", ""))
    score = int(body.get("score", 5))
    if kind not in ("movie", "series") or not code:
        raise web.HTTPBadRequest()
    st = db.set_rating(uid, kind, code, score)
    xp_earned = 0
    if st.get("is_new"):
        db.add_xp(uid, 5)
        xp_earned = 5
    return web.json_response({**st, "xp_earned": xp_earned})


async def api_review(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    body = await request.json()
    kind = body.get("kind", "")
    code = str(body.get("code", ""))
    review = str(body.get("review", "")).strip()
    if kind not in ("movie", "series") or not code or not review:
        return web.json_response({"ok": False, "reason": "invalid_input"}, status=400)
    saved = db.save_review(uid, kind, code, review)
    if not saved:
        return web.json_response({"ok": False, "reason": "empty_review"}, status=400)
    return web.json_response({"ok": True, "reviews": db.get_reviews(kind, code, limit=6)})


async def api_mood(request: web.Request) -> web.Response:
    _require_user(request)
    mood = request.query.get("mood", "fun")
    kind = request.query.get("kind", "all")
    if kind not in ("all", "movie", "series"):
        kind = "all"
    picks = db.get_mood_recommendations(mood, kind=kind, limit=4)
    return web.json_response({"items": [_serialize_item(it) for it in picks]})


async def api_quiz_photo(request: web.Request) -> web.Response:
    qid = int(request.match_info["qid"])
    conn = db.connect()
    cur = conn.cursor()
    cur.execute("SELECT photo_file_id, question_text FROM quiz_questions WHERE id = ?", (qid,))
    row = cur.fetchone()
    conn.close()
    if not row:
        raise web.HTTPNotFound()
    file_id, qtext = row
    bot = request.app.get("bot")
    if file_id and bot:
        if file_id in POSTER_CACHE:
            return web.Response(body=POSTER_CACHE[file_id], content_type="image/jpeg")
        try:
            tg_file = await bot.get_file(file_id)
            buf = await bot.download_file(tg_file.file_path)
            raw_bytes = buf.read()
            if len(POSTER_CACHE) >= 100:
                POSTER_CACHE.clear()
            POSTER_CACHE[file_id] = raw_bytes
            return web.Response(body=raw_bytes, content_type="image/jpeg")
        except Exception:
            pass
    svg = _placeholder_poster_svg(qtext or "Kadrdan Top", str(qid))
    return web.Response(body=svg, content_type="image/svg+xml")


async def api_games_state(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    prem = _is_premium(uid)
    gp = db.get_user_game_profile(uid)
    box_limit = _box_limit(uid)
    puzzle = db.get_next_emoji_puzzle(uid)
    if puzzle:
        puzzle = {
            "id": puzzle["id"],
            "emojis": puzzle["emojis"],
            "options": puzzle["options"],
            "movie_code": puzzle.get("movie_code"),
        }
    photo_quiz = db.get_next_quiz_for_user(uid)
    if photo_quiz:
        photo_quiz = {
            "id": photo_quiz["id"],
            "question_text": photo_quiz["question_text"],
            "options": photo_quiz["options"],
            "movie_code": photo_quiz.get("movie_code"),
            "photo_url": f"/api/quiz_photo/{photo_quiz['id']}" if photo_quiz.get("photo_file_id") else None,
        }
    battle = db.get_next_battle_for_user(uid)
    leaderboard = db.get_global_xp_leaderboard(10)

    return web.json_response({
        "premium": prem,
        "tokens": db.get_tokens(uid),
        "rank": gp,
        "energy_unlimited": prem,
        "energy_left": None if prem else max(0, config.FREE_DAILY_QUIZ_LIMIT - gp["quiz_used_today"]),
        "energy_limit": config.FREE_DAILY_QUIZ_LIMIT,
        "quiz_tokens_left": max(0, config.QUIZ_DAILY_TOKEN_LIMIT - gp.get("quiz_tokens_today", 0)),
        "quiz_tokens_limit": config.QUIZ_DAILY_TOKEN_LIMIT,
        "game_tokens_left": max(0, config.DAILY_GAME_TOKEN_CAP - gp.get("game_tokens_today", 0)),
        "game_tokens_limit": config.DAILY_GAME_TOKEN_CAP,
        "box_left": max(0, box_limit - gp["box_used_today"]),
        "box_limit": box_limit,
        "emoji_puzzle": puzzle,
        "photo_quiz": photo_quiz,
        "battle": battle,
        "leaderboard": leaderboard,
    })


async def api_games_quiz(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    body = await request.json()
    try:
        qid = int(body.get("question_id", 0))
        selected = int(body.get("selected_index", -1))
    except (ValueError, TypeError):
        return web.json_response({"ok": False, "reason": "invalid_input"}, status=400)
    if qid <= 0 or selected < 0:
        return web.json_response({"ok": False, "reason": "invalid_input"}, status=400)

    prem = _is_premium(uid)
    if not prem:
        allowed, used = db.consume_daily_limit(uid, "quiz", config.FREE_DAILY_QUIZ_LIMIT)
        if not allowed:
            return web.json_response({"ok": False, "reason": "limit_reached", "used": used}, status=429)

    reward = config.PREMIUM_TOKEN_MULTIPLIER if prem else 1
    res = db.submit_quiz_answer(
        uid, qid, selected, reward_tokens=reward, streak_bonus=2,
        daily_source_limit=config.QUIZ_DAILY_TOKEN_LIMIT,
        daily_token_cap=config.DAILY_GAME_TOKEN_CAP,
    )
    if res is None:
        return web.json_response({"ok": False, "reason": "already_answered"}, status=400)
    xp_earned = 0
    if res["is_correct"]:
        db.add_xp(uid, config.XP_PER_CORRECT, win_delta=1)
        xp_earned = config.XP_PER_CORRECT
    else:
        db.add_xp(uid, 2)
        xp_earned = 2
    return web.json_response({
        "ok": True,
        **res,
        "xp_earned": xp_earned,
        "tokens": db.get_tokens(uid),
        "rank": db.get_user_game_profile(uid),
    })


async def api_games_emoji(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    body = await request.json()
    try:
        puzzle_id = int(body.get("puzzle_id", 0))
        selected = int(body.get("selected_index", -1))
    except (ValueError, TypeError):
        return web.json_response({"ok": False, "reason": "invalid_input"}, status=400)
    if puzzle_id <= 0 or selected < 0:
        return web.json_response({"ok": False, "reason": "invalid_input"}, status=400)

    prem = _is_premium(uid)
    if not prem:
        allowed, used = db.consume_daily_limit(uid, "quiz", config.FREE_DAILY_QUIZ_LIMIT)
        if not allowed:
            return web.json_response({"ok": False, "reason": "limit_reached", "used": used}, status=429)

    reward = config.PREMIUM_TOKEN_MULTIPLIER if prem else 1
    res = db.submit_emoji_answer(
        uid, puzzle_id, selected, reward_tokens=reward, xp_reward=config.XP_PER_CORRECT,
        daily_source_limit=config.QUIZ_DAILY_TOKEN_LIMIT,
        daily_token_cap=config.DAILY_GAME_TOKEN_CAP,
    )
    if res is None:
        return web.json_response({"ok": False, "reason": "already_answered"}, status=400)
    return web.json_response({
        "ok": True,
        **res,
        "tokens": db.get_tokens(uid),
        "rank": db.get_user_game_profile(uid),
    })


async def api_games_box(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    tier = db.get_premium_tier(uid)
    limit = _box_limit(uid)
    res = db.open_lucky_box(
        uid, tier, limit, xp_reward=config.XP_PER_BOX,
        daily_token_cap=config.DAILY_GAME_TOKEN_CAP,
    )
    if res is None:
        return web.json_response({"ok": False, "reason": "limit_reached"}, status=429)
    return web.json_response({
        "ok": True,
        **res,
        "tokens": db.get_tokens(uid),
        "premium_active": _is_premium(uid),
    })


async def api_games_battle(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    body = await request.json()
    bid = int(body.get("battle_id", 0))
    choice = str(body.get("choice", ""))
    res = db.vote_battle(uid, bid, choice, xp_reward=5)
    if res is None:
        return web.json_response({"ok": False, "reason": "already_voted"}, status=400)
    return web.json_response({
        "ok": True,
        **res,
        "rank": db.get_user_game_profile(uid),
    })


async def api_premium_buy_tokens(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    body = await request.json()
    days = int(body.get("days", 0))
    consume_disc = False
    if days == 1:
        cost = config.TRIAL_DAY_TOKEN_COST
        if _is_premium(uid):
            return web.json_response({"ok": False, "reason": "already_premium"}, status=400)
    elif days in config.PREMIUM_PLANS:
        base_cost = config.PREMIUM_PLANS[days]["tokens"]
        discount = db.get_active_discount(uid)
        if discount and discount["percent"] > 0:
            cost = db.calc_discounted_price(base_cost, discount["percent"], minimum=1)
            consume_disc = True
        else:
            cost = base_cost
    else:
        raise web.HTTPBadRequest()

    res = db.spend_tokens_for_premium(uid, cost, days, 1, consume_discount=consume_disc)
    if res is None:
        return web.json_response({"ok": False, "reason": "insufficient_tokens", "need": cost}, status=400)
    return web.json_response({"ok": True, "days": days, "cost": cost, **res})


async def api_promo(request: web.Request) -> web.Response:
    user = _require_user(request)
    body = await request.json()
    code = str(body.get("code", ""))
    res = db.redeem_promo_code(user["user_id"], code)
    if not res["ok"]:
        return web.json_response(res, status=400)
    return web.json_response({**res, "tokens_balance": db.get_tokens(user["user_id"])})


async def api_profile_lists(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["user_id"]
    favs = db.get_favorites(uid, limit=20, offset=0)["items"]
    hist = db.get_watch_history(uid, limit=20, offset=0)["items"]
    return web.json_response({
        "favorites": [_serialize_item(it) for it in favs],
        "history": [_serialize_item(it) for it in hist],
    })


async def api_passport_png(request: web.Request) -> web.Response:
    user = _require_user(request)
    png = generate_passport_png(user["user_id"], user["full_name"])
    return web.Response(body=png, content_type="image/png")


def create_webapp(bot=None, bot_username: str = "", demo_user_id: int = 0) -> web.Application:
    app = web.Application()
    app["bot"] = bot
    app["bot_username"] = bot_username
    app["demo_user_id"] = demo_user_id

    # Ommaviy Google SEO sayti (UZFILM 52)
    register_site_routes(app)
    # Telegram Mini App
    app.router.add_get("/app", index_handler)
    app.router.add_static("/static", STATIC_DIR)

    app.router.add_get("/api/bootstrap", api_bootstrap)
    app.router.add_post("/api/check_subscription", api_check_subscription)
    app.router.add_get("/api/catalog", api_catalog)
    app.router.add_get("/api/mood", api_mood)
    app.router.add_get("/api/item/{kind}/{code}", api_item_detail)
    app.router.add_get("/api/poster/{kind}/{code}", api_poster)
    app.router.add_get("/api/quiz_photo/{qid}", api_quiz_photo)
    app.router.add_post("/api/favorite", api_favorite)
    app.router.add_post("/api/rate", api_rate)
    app.router.add_post("/api/review", api_review)
    app.router.add_get("/api/games/state", api_games_state)
    app.router.add_post("/api/games/quiz", api_games_quiz)
    app.router.add_post("/api/games/emoji", api_games_emoji)
    app.router.add_post("/api/games/box", api_games_box)
    app.router.add_post("/api/games/battle", api_games_battle)
    app.router.add_post("/api/premium/buy_tokens", api_premium_buy_tokens)
    app.router.add_post("/api/promo", api_promo)
    app.router.add_get("/api/profile/lists", api_profile_lists)
    app.router.add_get("/api/passport.png", api_passport_png)
    return app


async def start_webapp_runner(bot=None, bot_username: str = "", host: str = "0.0.0.0",
                              port: int = 8080, demo_user_id: int = 0) -> web.AppRunner:
    app = create_webapp(bot=bot, bot_username=bot_username, demo_user_id=demo_user_id)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    print(f"Mini App server ishga tushdi: http://{host}:{port}")
    return runner


if __name__ == "__main__":
    db.init_db()
    demo_uid = config.WEBAPP_DEMO_USER_ID or (config.ADMIN_IDS[0] if config.ADMIN_IDS else 10001)
    # Demo ko'rish uchun bazaga 2 ta namuna kino bo'lmasa ko'rinish chiroyli chiqishi uchun tekshiramiz (mavjud bazaga tegmaydi)
    app = create_webapp(demo_user_id=demo_uid)
    print(f"Mini App lokal ko'rish rejimi (Demo user: {demo_uid}): http://127.0.0.1:{config.WEBAPP_PORT}")
    web.run_app(app, host="127.0.0.1", port=config.WEBAPP_PORT)
