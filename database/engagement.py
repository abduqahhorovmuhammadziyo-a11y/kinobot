"""Foydalanuvchi faolligi: ko'rish tarixi, baholar, premyera obunalari va aqlli filtrlar."""

import time
from typing import Callable

from services.metadata import MOOD_GENRE_MAP, extract_title, strip_html


def _row_to_summary(kind: str, code: str, title: str | None, info: str, premium_level: int,
                    poster_file_id: str | None, year: int | None = None, genres: str | None = None,
                    language: str | None = None, rating_imdb: float | None = None,
                    views: int = 0) -> dict:
    return {
        "kind": kind,
        "code": code,
        "title": title or extract_title(info, code),
        "info": info,
        "premium_level": premium_level,
        "poster_file_id": poster_file_id,
        "year": year,
        "genres": genres,
        "language": language,
        "rating_imdb": rating_imdb,
        "views": views,
    }


def record_watch(connect: Callable, user_id: int, kind: str, code: str,
                 season: int = 0, episode: int = 0):
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO watch_history (user_id, kind, code, season, episode, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id, kind, code) DO UPDATE SET "
        "season = CASE WHEN excluded.season > 0 THEN excluded.season ELSE watch_history.season END, "
        "episode = CASE WHEN excluded.episode > 0 THEN excluded.episode ELSE watch_history.episode END, "
        "updated_at = excluded.updated_at",
        (user_id, kind, code, int(season), int(episode), now),
    )
    conn.commit()
    conn.close()


def get_last_watched_for_series(connect: Callable, user_id: int, code: str) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT season, episode, updated_at FROM watch_history "
        "WHERE user_id = ? AND kind = 'series' AND code = ?",
        (user_id, code),
    )
    row = cur.fetchone()
    conn.close()
    if row and row[0] > 0 and row[1] > 0:
        return {"season": row[0], "episode": row[1], "updated_at": row[2]}
    return None


def get_last_watched(connect: Callable, user_id: int) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT kind, code, season, episode, updated_at FROM watch_history "
        "WHERE user_id = ? ORDER BY updated_at DESC LIMIT 5",
        (user_id,),
    )
    rows = cur.fetchall()
    for kind, code, season, episode, updated_at in rows:
        table = "movies" if kind == "movie" else "series"
        cur.execute(
            f"SELECT title, info, premium_level, poster_file_id FROM {table} WHERE code = ?",
            (code,),
        )
        meta = cur.fetchone()
        if meta:
            conn.close()
            return {
                "kind": kind,
                "code": code,
                "season": season,
                "episode": episode,
                "updated_at": updated_at,
                "title": meta[0] or extract_title(meta[1], code),
                "premium_level": meta[2],
                "poster_file_id": meta[3],
            }
    conn.close()
    return None


def get_watch_history(connect: Callable, user_id: int, limit: int = 8, offset: int = 0) -> dict:
    conn = connect()
    cur = conn.cursor()
    base_sql = (
        "SELECT 'movie' AS kind, m.code, m.title, m.info, m.premium_level, m.poster_file_id, "
        "m.year, m.genres, m.language, m.rating_imdb, m.views, w.season, w.episode, w.updated_at "
        "FROM watch_history w JOIN movies m ON w.kind = 'movie' AND w.code = m.code WHERE w.user_id = ? "
        "UNION ALL "
        "SELECT 'series' AS kind, s.code, s.title, s.info, s.premium_level, s.poster_file_id, "
        "s.year, s.genres, s.language, s.rating_imdb, s.views, w.season, w.episode, w.updated_at "
        "FROM watch_history w JOIN series s ON w.kind = 'series' AND w.code = s.code WHERE w.user_id = ?"
    )
    cur.execute(f"SELECT COUNT(*) FROM ({base_sql})", (user_id, user_id))
    total = cur.fetchone()[0]
    cur.execute(
        f"SELECT * FROM ({base_sql}) ORDER BY updated_at DESC LIMIT ? OFFSET ?",
        (user_id, user_id, limit, offset),
    )
    rows = cur.fetchall()
    conn.close()
    items = []
    for r in rows:
        item = _row_to_summary(*r[:11])
        item["season"] = r[11]
        item["episode"] = r[12]
        item["updated_at"] = r[13]
        items.append(item)
    return {"items": items, "total": total}


def set_rating(connect: Callable, user_id: int, kind: str, code: str, score: int) -> dict:
    score = max(1, min(5, int(score)))
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM ratings WHERE user_id = ? AND kind = ? AND code = ?",
        (user_id, kind, code),
    )
    is_new = cur.fetchone() is None
    cur.execute(
        "INSERT INTO ratings (user_id, kind, code, score, updated_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id, kind, code) DO UPDATE SET "
        "score = excluded.score, updated_at = excluded.updated_at",
        (user_id, kind, code, score, now),
    )
    conn.commit()
    conn.close()
    res = get_rating_stats(connect, kind, code, user_id=user_id)
    res["is_new"] = is_new
    return res


def get_rating_stats(connect: Callable, kind: str, code: str, user_id: int | None = None) -> dict:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT COALESCE(AVG(score), 0), COUNT(*) FROM ratings WHERE kind = ? AND code = ?",
        (kind, code),
    )
    avg_val, count = cur.fetchone()
    user_score = None
    if user_id is not None:
        cur.execute(
            "SELECT score FROM ratings WHERE user_id = ? AND kind = ? AND code = ?",
            (user_id, kind, code),
        )
        row = cur.fetchone()
        if row:
            user_score = row[0]
    conn.close()
    return {"avg": float(avg_val or 0), "count": int(count or 0), "user_score": user_score}


def toggle_content_subscription(connect: Callable, user_id: int, kind: str, code: str) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM content_subscriptions WHERE user_id = ? AND kind = ? AND code = ?",
        (user_id, kind, code),
    )
    if cur.fetchone():
        cur.execute(
            "DELETE FROM content_subscriptions WHERE user_id = ? AND kind = ? AND code = ?",
            (user_id, kind, code),
        )
        subscribed = False
    else:
        cur.execute(
            "INSERT INTO content_subscriptions (user_id, kind, code, created_at) VALUES (?, ?, ?, ?)",
            (user_id, kind, code, int(time.time())),
        )
        subscribed = True
    conn.commit()
    conn.close()
    return subscribed


def is_content_subscribed(connect: Callable, user_id: int, kind: str, code: str) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM content_subscriptions WHERE user_id = ? AND kind = ? AND code = ?",
        (user_id, kind, code),
    )
    found = cur.fetchone() is not None
    conn.close()
    return found


def get_content_subscribers(connect: Callable, kind: str, code: str) -> list[int]:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id FROM content_subscriptions WHERE kind = ? AND code = ?",
        (kind, code),
    )
    ids = [row[0] for row in cur.fetchall()]
    conn.close()
    return ids


def get_adjacent_episodes(connect: Callable, code: str, season: int, episode: int) -> dict:
    """Serialning joriy qismiga nisbatan oldingi va keyingi qismlarini qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT season_number, episode_number FROM episodes "
        "WHERE series_code = ? ORDER BY season_number ASC, episode_number ASC",
        (code,),
    )
    all_eps = cur.fetchall()
    conn.close()
    target = (int(season), int(episode))
    prev_ep, next_ep = None, None
    for idx, pair in enumerate(all_eps):
        if pair == target:
            if idx > 0:
                prev_ep = all_eps[idx - 1]
            if idx + 1 < len(all_eps):
                next_ep = all_eps[idx + 1]
            break
    return {"prev": prev_ep, "next": next_ep}


def _matches_year_bucket(year: int | None, year_bucket: str) -> bool:
    if year_bucket == "all":
        return True
    if not year:
        return False
    if year_bucket == "2025":
        return year >= 2025
    if year_bucket == "2023":
        return 2023 <= year <= 2024
    if year_bucket == "2020":
        return 2020 <= year <= 2022
    if year_bucket == "old":
        return year <= 2019
    return True


def _matches_token(haystack: str | None, info: str, token: str) -> bool:
    if token == "all":
        return True
    target = token.casefold()
    # O'zbekcha apostrof farqlarini yumshatish
    norm = lambda s: (s or "").casefold().replace("'", "").replace("’", "").replace("ʻ", "").replace("`", "")
    field_txt = norm(haystack)
    info_txt = norm(strip_html(info))
    if target == "ozbek":
        return "ozbek" in field_txt or "uzbek" in field_txt or "ozbek" in info_txt or "uzbek" in info_txt
    if target == "qorqinchli":
        return any(w in field_txt or w in info_txt for w in ("qorqinch", "ujas", "horror"))
    return target in field_txt or target in info_txt


def filter_content(connect: Callable, kind: str = "all", genre: str = "all",
                   year_bucket: str = "all", lang: str = "all", min_rating: float = 0.0,
                   sort: str = "latest", limit: int = 8, offset: int = 0) -> dict:
    """Kino va seriallarni tur, janr, yil, til va reyting bo'yicha filtrlaydi."""
    conn = connect()
    cur = conn.cursor()
    rows = []
    if kind in ("all", "movie"):
        cur.execute(
            "SELECT 'movie', code, title, info, premium_level, poster_file_id, "
            "year, genres, language, rating_imdb, views, added_date, rowid FROM movies"
        )
        rows.extend(cur.fetchall())
    if kind in ("all", "series"):
        cur.execute(
            "SELECT 'series', code, title, info, premium_level, poster_file_id, "
            "year, genres, language, rating_imdb, views, added_date, rowid FROM series"
        )
        rows.extend(cur.fetchall())
    conn.close()

    matched = []
    for r in rows:
        (k, code, title, info, lvl, poster, year, genres, language, rating_imdb, views, added_date, rid) = r
        if not _matches_year_bucket(year, year_bucket):
            continue
        if not _matches_token(genres, info, genre):
            continue
        if not _matches_token(language, info, lang):
            continue
        if min_rating > 0 and (rating_imdb is None or rating_imdb < min_rating):
            continue
        item = _row_to_summary(k, code, title, info, lvl, poster, year, genres, language, rating_imdb, views)
        matched.append((added_date or "", rid, views or 0, rating_imdb or 0.0, item))

    if sort == "top":
        matched.sort(key=lambda x: (x[2], x[1]), reverse=True)
    elif sort == "rating":
        matched.sort(key=lambda x: (x[3], x[2], x[1]), reverse=True)
    else:
        matched.sort(key=lambda x: (x[0], x[1]), reverse=True)

    total = len(matched)
    page_items = [x[4] for x in matched[offset:offset + limit]]
    return {"items": page_items, "total": total}


def get_similar_content(connect: Callable, kind: str, code: str, limit: int = 6) -> list[dict]:
    """Janr va turiga qarab o'xshash kino yoki seriallarni qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    table = "movies" if kind == "movie" else "series"
    cur.execute(f"SELECT genres, year FROM {table} WHERE code = ?", (code,))
    base = cur.fetchone()
    base_genres = set()
    base_year = None
    if base:
        if base[0]:
            base_genres = {g.strip().casefold() for g in base[0].split(",") if g.strip()}
        base_year = base[1]

    cur.execute(
        "SELECT 'movie', code, title, info, premium_level, poster_file_id, year, genres, language, rating_imdb, views "
        "FROM movies "
        "UNION ALL "
        "SELECT 'series', code, title, info, premium_level, poster_file_id, year, genres, language, rating_imdb, views "
        "FROM series"
    )
    rows = cur.fetchall()
    conn.close()

    scored = []
    for r in rows:
        k, c = r[0], r[1]
        if c == code:
            continue
        genres_str = r[7] or ""
        info_cf = strip_html(r[3]).casefold()
        score = 1 if k == kind else 0
        for g in base_genres:
            if g in genres_str.casefold() or g in info_cf:
                score += 3
        if base_year and r[6] and abs(base_year - r[6]) <= 3:
            score += 1
        item = _row_to_summary(*r)
        scored.append((score, item["views"], item))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in scored[:limit]]


def get_mood_recommendations(connect: Callable, mood: str, kind: str = "all", limit: int = 3) -> list[dict]:
    """Kayfiyat va formatga qarab eng mos kino/seriallarni tanlab beradi."""
    target_genres = MOOD_GENRE_MAP.get(mood, [])
    conn = connect()
    cur = conn.cursor()
    rows = []
    if kind in ("all", "movie"):
        cur.execute(
            "SELECT 'movie', code, title, info, premium_level, poster_file_id, year, genres, language, rating_imdb, views "
            "FROM movies"
        )
        rows.extend(cur.fetchall())
    if kind in ("all", "series"):
        cur.execute(
            "SELECT 'series', code, title, info, premium_level, poster_file_id, year, genres, language, rating_imdb, views "
            "FROM series"
        )
        rows.extend(cur.fetchall())
    conn.close()

    scored = []
    for r in rows:
        genres_cf = (r[7] or "").casefold()
        info_cf = strip_html(r[3]).casefold()
        score = 0
        for g in target_genres:
            if g in genres_cf or g in info_cf:
                score += 3
        if r[9]:
            score += 1
        item = _row_to_summary(*r)
        scored.append((score, item["views"], item))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [x[2] for x in scored[:limit]]


def get_user_profile_stats(connect: Callable, user_id: int) -> dict:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM watch_history WHERE user_id = ?", (user_id,))
    watched = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM favorites WHERE user_id = ?", (user_id,))
    favorites = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM ratings WHERE user_id = ?", (user_id,))
    ratings_count = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM content_subscriptions WHERE user_id = ?", (user_id,))
    subs_count = cur.fetchone()[0]
    conn.close()
    return {
        "watched": watched,
        "favorites": favorites,
        "ratings": ratings_count,
        "subscriptions": subs_count,
    }


def toggle_episode_reaction(connect: Callable, user_id: int, code: str,
                            season: int, episode: int, value: int) -> dict:
    """Serial qismiga 👍 (1) yoki 👎 (-1) reaksiya qo'yadi / olib tashlaydi."""
    value = 1 if int(value) >= 1 else -1
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT reaction FROM episode_reactions "
        "WHERE user_id = ? AND series_code = ? AND season_number = ? AND episode_number = ?",
        (user_id, code, int(season), int(episode)),
    )
    row = cur.fetchone()
    if row and row[0] == value:
        cur.execute(
            "DELETE FROM episode_reactions "
            "WHERE user_id = ? AND series_code = ? AND season_number = ? AND episode_number = ?",
            (user_id, code, int(season), int(episode)),
        )
        user_reaction = 0
    else:
        cur.execute(
            "INSERT INTO episode_reactions (user_id, series_code, season_number, episode_number, reaction, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id, series_code, season_number, episode_number) DO UPDATE SET "
            "reaction = excluded.reaction, updated_at = excluded.updated_at",
            (user_id, code, int(season), int(episode), value, now),
        )
        user_reaction = value
    conn.commit()
    conn.close()
    stats = get_episode_reactions(connect, code, season, episode)
    stats["user_reaction"] = user_reaction
    return stats


def get_episode_reactions(connect: Callable, code: str, season: int, episode: int) -> dict:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT COALESCE(SUM(CASE WHEN reaction = 1 THEN 1 ELSE 0 END), 0), "
        "COALESCE(SUM(CASE WHEN reaction = -1 THEN 1 ELSE 0 END), 0) "
        "FROM episode_reactions WHERE series_code = ? AND season_number = ? AND episode_number = ?",
        (code, int(season), int(episode)),
    )
    likes, dislikes = cur.fetchone()
    conn.close()
    return {"likes": int(likes or 0), "dislikes": int(dislikes or 0)}
