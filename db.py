import sqlite3
import os
import re
import time
from difflib import SequenceMatcher
from html import unescape

from config import DB_NAME as _DEFAULT_DB_NAME
from services.metadata import extract_title, normalize_search_text, parse_info_metadata, strip_html
from database import engagement as _eng
from database import quiz as _quiz
from database import games as _games
from database import premium as _prem

DB_NAME = _DEFAULT_DB_NAME


def connect():
    conn = sqlite3.connect(DB_NAME, timeout=10)
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_db():
    db_dir = os.path.dirname(DB_NAME)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS movies (
            code TEXT PRIMARY KEY,
            video_file_id TEXT NOT NULL,
            info TEXT NOT NULL,
            added_date TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Eski bazada "movies" jadvali poster_file_id ustunisiz yaratilgan
    # bo'lishi mumkin - shuning uchun mavjud ustunlarni tekshirib,
    # yetishmasa qo'shib qo'yamiz (migratsiya)
    cur.execute("PRAGMA table_info(movies)")
    existing_columns = [row[1] for row in cur.fetchall()]
    if "poster_file_id" not in existing_columns:
        cur.execute("ALTER TABLE movies ADD COLUMN poster_file_id TEXT")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS series (
            code TEXT PRIMARY KEY,
            poster_file_id TEXT,
            info TEXT NOT NULL,
            seasons_count INTEGER NOT NULL,
            added_date TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS episodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            series_code TEXT NOT NULL,
            season_number INTEGER NOT NULL,
            episode_number INTEGER NOT NULL,
            video_file_id TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            joined_date TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Premium-kontent belgisi (eski bazada bu ustun yo'q: hammasi oddiy/bepul bo'lib qoladi)
    for table in ("movies", "series"):
        cur.execute(f"PRAGMA table_info({table})")
        if "is_premium" not in [row[1] for row in cur.fetchall()]:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN is_premium INTEGER NOT NULL DEFAULT 0")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS premium_users (
            user_id INTEGER PRIMARY KEY,
            expires_at INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            charge_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            days INTEGER NOT NULL,
            created_at INTEGER NOT NULL
        )
    """)
    # Kirish reklamasi
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ad_gate (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            url TEXT,
            version INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ad_passed (
            user_id INTEGER NOT NULL,
            version INTEGER NOT NULL,
            PRIMARY KEY (user_id, version)
        )
    """)
    # Karta orqali to'lov cheklari
    cur.execute("""
        CREATE TABLE IF NOT EXISTS payment_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            file_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at INTEGER NOT NULL,
            decided_at INTEGER
        )
    """)
    # Tekin premium: takliflar va reklama topshirig'i
    cur.execute("""
        CREATE TABLE IF NOT EXISTS referrals (
            user_id INTEGER PRIMARY KEY,
            referrer_id INTEGER NOT NULL,
            confirmed INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL,
            confirmed_at INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ref_rewards (
            referrer_id INTEGER PRIMARY KEY,
            rewarded INTEGER NOT NULL DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ad_task (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            url TEXT,
            version INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            updated_at INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ad_task_done (
            user_id INTEGER NOT NULL,
            version INTEGER NOT NULL,
            PRIMARY KEY (user_id, version)
        )
    """)
    # uzfilmtoken hamyonlari
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wallets (
            user_id INTEGER PRIMARY KEY,
            tokens INTEGER NOT NULL DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS token_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            delta INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )
    """)
    # Taklif / shikoyat / buyurtmalar
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            text TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at INTEGER NOT NULL
        )
    """)
    # Foydalanuvchi qaysi manbadan (masalan Instagram) kelgani
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_sources (
            user_id INTEGER PRIMARY KEY,
            source TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            passed INTEGER NOT NULL DEFAULT 0
        )
    """)
    # Homiy kanallar/guruhlar (pullik obunachi qo'shish xizmati)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sponsors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            username TEXT,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            target INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            added_at INTEGER NOT NULL,
            finished_at INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sponsor_users (
            sponsor_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            first_status TEXT NOT NULL,
            joined INTEGER NOT NULL DEFAULT 0,
            first_seen INTEGER NOT NULL,
            joined_at INTEGER,
            PRIMARY KEY (sponsor_id, user_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS sponsor_join_requests (
            sponsor_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            requested_at INTEGER NOT NULL,
            PRIMARY KEY (sponsor_id, user_id)
        )
    """)
    # Premium darajalari (migratsiya)
    cur.execute("PRAGMA table_info(premium_users)")
    if "tier" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE premium_users ADD COLUMN tier INTEGER NOT NULL DEFAULT 1")
    cur.execute("PRAGMA table_info(payment_requests)")
    pr_cols = [row[1] for row in cur.fetchall()]
    if "tier" not in pr_cols:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN tier INTEGER NOT NULL DEFAULT 1")
    if "days" not in pr_cols:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN days INTEGER NOT NULL DEFAULT 30")
    if "amount" not in pr_cols:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN amount INTEGER")
    if "discount_code" not in pr_cols:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN discount_code TEXT")
    if "discount_percent" not in pr_cols:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN discount_percent INTEGER NOT NULL DEFAULT 0")
    # Admin paneldan boshqariladigan kino reklama / e'lon kanallari
    cur.execute("""
        CREATE TABLE IF NOT EXISTS announce_channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL UNIQUE,
            username TEXT,
            title TEXT NOT NULL,
            url TEXT,
            added_at INTEGER NOT NULL
        )
    """)
    for table in ("movies", "series"):
        cur.execute(f"PRAGMA table_info({table})")
        if "premium_level" not in [row[1] for row in cur.fetchall()]:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN premium_level INTEGER NOT NULL DEFAULT 0")
            cur.execute(f"UPDATE {table} SET premium_level = 1 WHERE is_premium = 1")
    cur.execute("PRAGMA table_info(movies)")
    if "hd_video_file_id" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE movies ADD COLUMN hd_video_file_id TEXT")
    # Yagona Premium modeli: kontent oddiy (0) yoki Premium (1)
    for table in ("movies", "series"):
        cur.execute(f"UPDATE {table} SET premium_level = 1 WHERE premium_level > 1")
    cur.execute("PRAGMA table_info(ad_gate)")
    if "enabled" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE ad_gate ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS favorites (
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            code TEXT NOT NULL,
            added_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, kind, code)
        )
    """)
    for table in ("movies", "series"):
        cur.execute(f"PRAGMA table_info({table})")
        if "views" not in [row[1] for row in cur.fetchall()]:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN views INTEGER NOT NULL DEFAULT 0")
    cur.execute("PRAGMA table_info(premium_users)")
    if "reminded_expiry" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE premium_users ADD COLUMN reminded_expiry INTEGER NOT NULL DEFAULT 0")

    # 1-bosqich: Strukturali metama'lumotlar va yangi faollik jadvallari
    meta_columns = {
        "title": "TEXT",
        "year": "INTEGER",
        "genres": "TEXT",
        "country": "TEXT",
        "language": "TEXT",
        "rating_imdb": "REAL",
        "duration_min": "INTEGER",
    }
    for table in ("movies", "series"):
        cur.execute(f"PRAGMA table_info({table})")
        existing = {row[1] for row in cur.fetchall()}
        for col, col_type in meta_columns.items():
            if col not in existing:
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
        cur.execute(f"SELECT code, info, title FROM {table} WHERE title IS NULL OR title = ''")
        for code, info, _ in cur.fetchall():
            meta = parse_info_metadata(info, code)
            cur.execute(
                f"UPDATE {table} SET title = ?, year = COALESCE(year, ?), genres = COALESCE(genres, ?), "
                f"country = COALESCE(country, ?), language = COALESCE(language, ?), "
                f"rating_imdb = COALESCE(rating_imdb, ?), duration_min = COALESCE(duration_min, ?) "
                f"WHERE code = ?",
                (
                    meta["title"], meta["year"], meta["genres"], meta["country"],
                    meta["language"], meta["rating_imdb"], meta["duration_min"], code,
                ),
            )

    cur.execute("""
        CREATE TABLE IF NOT EXISTS watch_history (
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            code TEXT NOT NULL,
            season INTEGER NOT NULL DEFAULT 0,
            episode INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, kind, code)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ratings (
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            code TEXT NOT NULL,
            score INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, kind, code)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS content_subscriptions (
            user_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            code TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, kind, code)
        )
    """)
    # 2-bosqich: Viktorina, streak va qisqa sharhlar
    cur.execute("PRAGMA table_info(ratings)")
    if "review" not in {row[1] for row in cur.fetchall()}:
        cur.execute("ALTER TABLE ratings ADD COLUMN review TEXT")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS quiz_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question_text TEXT NOT NULL,
            photo_file_id TEXT,
            options_json TEXT NOT NULL,
            correct_index INTEGER NOT NULL,
            movie_code TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS quiz_attempts (
            user_id INTEGER NOT NULL,
            question_id INTEGER NOT NULL,
            selected_index INTEGER NOT NULL,
            is_correct INTEGER NOT NULL,
            answered_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, question_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_streaks (
            user_id INTEGER PRIMARY KEY,
            current_streak INTEGER NOT NULL DEFAULT 0,
            best_streak INTEGER NOT NULL DEFAULT 0,
            last_play_day TEXT,
            total_correct INTEGER NOT NULL DEFAULT 0,
            total_played INTEGER NOT NULL DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS episode_reactions (
            user_id INTEGER NOT NULL,
            series_code TEXT NOT NULL,
            season_number INTEGER NOT NULL,
            episode_number INTEGER NOT NULL,
            reaction INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, series_code, season_number, episode_number)
        )
    """)
    # 7-bosqich: TMDB resurslari va qisqa video (treyler) ustunlari
    tmdb_columns = {
        "trailer_video_file_id": "TEXT",
        "trailer_url": "TEXT",
        "tmdb_id": "INTEGER",
        "backdrop_url": "TEXT",
        "cast_names": "TEXT",
        "director": "TEXT",
        "imdb_id": "TEXT",
    }
    for table in ("movies", "series"):
        cur.execute(f"PRAGMA table_info({table})")
        existing = {row[1] for row in cur.fetchall()}
        for col, col_type in tmdb_columns.items():
            if col not in existing:
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS bot_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_digest_log (
            day_key TEXT PRIMARY KEY,
            code TEXT,
            is_special INTEGER NOT NULL DEFAULT 0,
            sent_users INTEGER NOT NULL DEFAULT 0,
            failed_users INTEGER NOT NULL DEFAULT 0,
            sent_channels INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL
        )
    """)
    _quiz.seed_starter_quizzes(cur)
    _games.init_games_tables(cur)
    _prem.init_premium_tables(cur)
    conn.commit()
    try:
        cur.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    finally:
        cur.close()
        conn.close()


# ============ FILMLAR ============
def add_movie(code: str, poster_file_id: str, video_file_id: str, info: str, premium_level: int = 0,
              hd_video_file_id: str = None, meta: dict | None = None,
              trailer_video_file_id: str = None, trailer_url: str = None):
    """premium_level: 0 - oddiy, 1 - Standart premium, 2 - VIP premium. hd_video_file_id - 1080p versiya (ixtiyoriy)"""
    level = max(0, min(int(premium_level), 2))
    parsed = parse_info_metadata(info, code)
    if meta:
        parsed.update({k: v for k, v in meta.items() if v is not None})
    eff_trailer_url = trailer_url if trailer_url is not None else parsed.get("trailer_url")
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO movies "
        "(code, poster_file_id, video_file_id, info, is_premium, premium_level, hd_video_file_id, "
        "title, year, genres, country, language, rating_imdb, duration_min, "
        "trailer_video_file_id, trailer_url, tmdb_id, backdrop_url, cast_names, director, imdb_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            code, poster_file_id, video_file_id, info, 1 if level > 0 else 0, level, hd_video_file_id,
            parsed["title"], parsed["year"], parsed["genres"], parsed["country"],
            parsed["language"], parsed["rating_imdb"], parsed["duration_min"],
            trailer_video_file_id, eff_trailer_url,
            parsed.get("tmdb_id"), parsed.get("backdrop_url"), parsed.get("cast_names"),
            parsed.get("director"), parsed.get("imdb_id"),
        ),
    )
    conn.commit()
    conn.close()


def get_movie(code: str):
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT code, poster_file_id, video_file_id, info, premium_level, hd_video_file_id, "
        "title, year, genres, country, language, rating_imdb, duration_min, views, "
        "trailer_video_file_id, trailer_url, tmdb_id, backdrop_url, cast_names, director, imdb_id "
        "FROM movies WHERE code = ?",
        (code,),
    )
    row = cur.fetchone()
    conn.close()
    if row:
        return {
            "code": row[0], "poster_file_id": row[1], "video_file_id": row[2], "info": row[3],
            "premium_level": row[4], "is_premium": row[4] > 0, "hd_video_file_id": row[5],
            "title": row[6] or extract_title(row[3], row[0]),
            "year": row[7], "genres": row[8], "country": row[9], "language": row[10],
            "rating_imdb": row[11], "duration_min": row[12], "views": row[13] or 0,
            "trailer_video_file_id": row[14], "trailer_url": row[15], "tmdb_id": row[16],
            "backdrop_url": row[17], "cast_names": row[18], "director": row[19], "imdb_id": row[20],
        }
    return None


def set_movie_hd(code: str, hd_video_file_id: str) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("UPDATE movies SET hd_video_file_id = ? WHERE code = ?", (hd_video_file_id, code))
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def get_movies_without_hd(limit: int = 60):
    """1080p versiyasi yo'q kinolar kodlari (yangilari birinchi)"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT code FROM movies WHERE hd_video_file_id IS NULL OR hd_video_file_id = '' "
        "ORDER BY rowid DESC LIMIT ?",
        (limit,)
    )
    codes = [row[0] for row in cur.fetchall()]
    conn.close()
    return codes


def count_movies_without_hd() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM movies WHERE hd_video_file_id IS NULL OR hd_video_file_id = ''")
    count = cur.fetchone()[0]
    conn.close()
    return count


def delete_movie(code: str) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM movies WHERE code = ?", (code,))
    deleted = cur.rowcount > 0
    if deleted:
        for tbl in ("favorites", "watch_history", "ratings", "content_subscriptions"):
            cur.execute(f"DELETE FROM {tbl} WHERE kind = 'movie' AND code = ?", (code,))
    conn.commit()
    conn.close()
    return deleted


def count_movies() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM movies")
    count = cur.fetchone()[0]
    conn.close()
    return count


def get_next_free_code(start_code: int = 1001, reserved: set[str] | None = None) -> str:
    """movies va series jadvallaridagi eng katta raqamli koddan keyingi bo'sh kodni qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT code FROM movies UNION SELECT code FROM series")
    nums = []
    for (raw_code,) in cur.fetchall():
        s = str(raw_code).strip() if raw_code is not None else ""
        if s.isdigit():
            nums.append(int(s))
    conn.close()
    if reserved:
        for raw_code in reserved:
            s = str(raw_code).strip() if raw_code is not None else ""
            if s.isdigit():
                nums.append(int(s))
    if not nums:
        return str(start_code)
    return str(max(nums) + 1)


# ============ SERIALLAR ============
def add_series(code: str, poster_file_id: str, info: str, seasons_count: int, premium_level: int = 0,
               meta: dict | None = None, trailer_video_file_id: str = None, trailer_url: str = None):
    """premium_level: 0 - oddiy, 1 - Standart premium, 2 - VIP premium"""
    level = max(0, min(int(premium_level), 2))
    parsed = parse_info_metadata(info, code)
    if meta:
        parsed.update({k: v for k, v in meta.items() if v is not None})
    eff_trailer_url = trailer_url if trailer_url is not None else parsed.get("trailer_url")
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO series "
        "(code, poster_file_id, info, seasons_count, is_premium, premium_level, "
        "title, year, genres, country, language, rating_imdb, duration_min, "
        "trailer_video_file_id, trailer_url, tmdb_id, backdrop_url, cast_names, director, imdb_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            code, poster_file_id, info, seasons_count, 1 if level > 0 else 0, level,
            parsed["title"], parsed["year"], parsed["genres"], parsed["country"],
            parsed["language"], parsed["rating_imdb"], parsed["duration_min"],
            trailer_video_file_id, eff_trailer_url,
            parsed.get("tmdb_id"), parsed.get("backdrop_url"), parsed.get("cast_names"),
            parsed.get("director"), parsed.get("imdb_id"),
        ),
    )
    conn.commit()
    conn.close()


def get_series(code: str):
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT code, poster_file_id, info, seasons_count, premium_level, "
        "title, year, genres, country, language, rating_imdb, duration_min, views, "
        "trailer_video_file_id, trailer_url, tmdb_id, backdrop_url, cast_names, director, imdb_id "
        "FROM series WHERE code = ?",
        (code,),
    )
    row = cur.fetchone()
    conn.close()
    if row:
        return {
            "code": row[0], "poster_file_id": row[1], "info": row[2], "seasons_count": row[3],
            "premium_level": row[4], "is_premium": row[4] > 0,
            "title": row[5] or extract_title(row[2], row[0]),
            "year": row[6], "genres": row[7], "country": row[8], "language": row[9],
            "rating_imdb": row[10], "duration_min": row[11], "views": row[12] or 0,
            "trailer_video_file_id": row[13], "trailer_url": row[14], "tmdb_id": row[15],
            "backdrop_url": row[16], "cast_names": row[17], "director": row[18], "imdb_id": row[19],
        }
    return None


def delete_series(code: str) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM episodes WHERE series_code = ?", (code,))
    cur.execute("DELETE FROM series WHERE code = ?", (code,))
    deleted = cur.rowcount > 0
    if deleted:
        for tbl in ("favorites", "watch_history", "ratings", "content_subscriptions"):
            cur.execute(f"DELETE FROM {tbl} WHERE kind = 'series' AND code = ?", (code,))
    conn.commit()
    conn.close()
    return deleted


def count_series() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM series")
    count = cur.fetchone()[0]
    conn.close()
    return count


# ============ QISMLAR ============
def add_episode(series_code: str, season_number: int, episode_number: int, video_file_id: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO episodes (series_code, season_number, episode_number, video_file_id) VALUES (?, ?, ?, ?)",
        (series_code, season_number, episode_number, video_file_id)
    )
    conn.commit()
    conn.close()


def get_episodes(series_code: str, season_number: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT episode_number, video_file_id FROM episodes WHERE series_code = ? AND season_number = ? ORDER BY episode_number",
        (series_code, season_number)
    )
    rows = cur.fetchall()
    conn.close()
    return [{"episode_number": row[0], "video_file_id": row[1]} for row in rows]


def get_episode(series_code: str, season_number: int, episode_number: int):
    """Bitta qismni qaytaradi yoki topilmasa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT episode_number, video_file_id FROM episodes "
        "WHERE series_code = ? AND season_number = ? AND episode_number = ?",
        (series_code, season_number, episode_number)
    )
    row = cur.fetchone()
    conn.close()
    if row:
        return {"episode_number": row[0], "video_file_id": row[1]}
    return None


def get_next_episode_number(series_code: str, season_number: int) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT MAX(episode_number) FROM episodes WHERE series_code = ? AND season_number = ?",
        (series_code, season_number)
    )
    row = cur.fetchone()
    conn.close()
    max_ep = row[0] if row and row[0] is not None else 0
    return max_ep + 1


def delete_episode(series_code: str, season_number: int, episode_number: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "DELETE FROM episodes WHERE series_code = ? AND season_number = ? AND episode_number = ?",
        (series_code, season_number, episode_number)
    )
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def get_episodes_count(series_code: str, season_number: int) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*) FROM episodes WHERE series_code = ? AND season_number = ?",
        (series_code, season_number)
    )
    count = cur.fetchone()[0]
    conn.close()
    return count


def set_seasons_count(series_code: str, seasons_count: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("UPDATE series SET seasons_count = ? WHERE code = ?", (seasons_count, series_code))
    conn.commit()
    conn.close()


def clear_season_episodes(series_code: str, season_number: int) -> int:
    """Mavsumdagi barcha qismlarni o'chiradi (boshqa mavsumlarga tegmaydi).
    O'chirilgan sonni qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "DELETE FROM episodes WHERE series_code = ? AND season_number = ?",
        (series_code, season_number)
    )
    removed = cur.rowcount
    conn.commit()
    conn.close()
    return removed


def delete_season(series_code: str, season_number: int) -> int:
    """Mavsumni barcha qismlari bilan o'chiradi, undan keyingi mavsumlarni bir raqamga suradi
    va serialdagi mavsumlar sonini kamaytiradi. O'chirilgan qismlar sonini qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "DELETE FROM episodes WHERE series_code = ? AND season_number = ?",
        (series_code, season_number)
    )
    removed = cur.rowcount
    cur.execute(
        "UPDATE episodes SET season_number = season_number - 1 WHERE series_code = ? AND season_number > ?",
        (series_code, season_number)
    )
    cur.execute(
        "UPDATE series SET seasons_count = seasons_count - 1 WHERE code = ? AND seasons_count > 0",
        (series_code,)
    )
    conn.commit()
    conn.close()
    return removed


# ============ PREMIUM ============
def get_premium_info(user_id: int):
    """(tugash vaqti, daraja) yoki None. Muddati o'tgan bo'lsa ham qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT expires_at, tier FROM premium_users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return (row[0], row[1]) if row else None


def get_premium_expiry(user_id: int):
    """Premium tugash vaqti (unix soniya) yoki None. Muddati o'tgan bo'lsa ham qaytaradi."""
    info = get_premium_info(user_id)
    return info[0] if info else None


def get_premium_tier(user_id: int) -> int:
    """Faol premium darajasi: 0 - yo'q, 1 - Standart, 2 - VIP, 3 - Ultra"""
    info = get_premium_info(user_id)
    if info and info[0] > int(time.time()):
        return info[1]
    return 0


def is_premium_active(user_id: int) -> bool:
    return get_premium_tier(user_id) > 0


def _apply_premium(cur, user_id: int, days: int, tier: int, now: int):
    """Premiumni beradi/uzaytiradi (tranzaksiya ichida chaqiriladi).
    - Shu yoki yuqoriroq daraja faol bo'lsa: daraja saqlanadi, muddat qo'shiladi.
    - Yangi yoki yuqoriroq tarif olinsa: yangi muddat hozirdan boshlanadi.
    (new_expiry, new_tier) qaytaradi."""
    cur.execute("SELECT expires_at, tier FROM premium_users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    active = row is not None and row[0] > now
    if active and row[1] >= tier:
        new_tier = row[1]
        new_expiry = row[0] + days * 86400
    else:
        new_tier = tier
        new_expiry = now + days * 86400
    cur.execute(
        "INSERT OR REPLACE INTO premium_users (user_id, expires_at, tier, reminded_expiry) VALUES (?, ?, ?, 0)",
        (user_id, new_expiry, new_tier)
    )
    return new_expiry, new_tier


def grant_premium(user_id: int, days: int, tier: int = 1):
    """Premiumni `days` kunga beradi. (yangi tugash vaqti, daraja) qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    result = _apply_premium(cur, user_id, days, tier, int(time.time()))
    conn.commit()
    conn.close()
    return result


def revoke_premium(user_id: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM premium_users WHERE user_id = ?", (user_id,))
    removed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return removed


def count_active_premium() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM premium_users WHERE expires_at > ?", (int(time.time()),))
    count = cur.fetchone()[0]
    conn.close()
    return count


def get_active_premium_ids() -> set:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM premium_users WHERE expires_at > ?", (int(time.time()),))
    ids = {row[0] for row in cur.fetchall()}
    conn.close()
    return ids


def get_payments_summary():
    """(to'lovlar soni, jami Stars) qaytaradi"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM payments")
    count, total = cur.fetchone()
    conn.close()
    return count, total


def set_content_level(kind: str, code: str, level: int) -> bool:
    """Kino ('movie') yoki serialning ('series') darajasini o'rnatadi: 0 - oddiy, 1 - Premium."""
    table = {"movie": "movies", "series": "series"}.get(kind)
    if table is None:
        raise ValueError("kind 'movie' yoki 'series' bo'lishi kerak")
    level = max(0, min(int(level), 1))
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        f"UPDATE {table} SET premium_level = ?, is_premium = ? WHERE code = ?",
        (level, 1 if level > 0 else 0, code)
    )
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


# ============ FOYDALANUVCHILAR ============
def add_user(user_id: int) -> bool:
    """Yangi foydalanuvchi qo'shadi. Yangi bo'lsa True, avvaldan bor bo'lsa False qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
    is_new = cur.rowcount > 0
    conn.commit()
    conn.close()
    return is_new


def get_all_users():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users")
    rows = cur.fetchall()
    conn.close()
    return [row[0] for row in rows]


def remove_user(user_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def count_users() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    count = cur.fetchone()[0]
    conn.close()
    return count


# ============ KIRISH REKLAMASI ============
def get_ad_settings():
    """{'url', 'version', 'updated_at', 'enabled'} yoki None (reklama hech qachon o'rnatilmagan bo'lsa)"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT url, version, updated_at, enabled FROM ad_gate WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    if not row or not row[0]:
        return None
    return {"url": row[0], "version": row[1], "updated_at": row[2], "enabled": bool(row[3])}


def get_ad():
    """Faol (yoqilgan) majburiy reklama yoki None"""
    ad = get_ad_settings()
    return ad if ad and ad["enabled"] else None


def set_ad(url: str) -> int:
    """Yangi reklama o'rnatadi va yoqadi (versiya +1: hamma qaytadan o'tishi kerak)."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT version FROM ad_gate WHERE id = 1")
    row = cur.fetchone()
    version = (row[0] if row else 0) + 1
    cur.execute(
        "INSERT OR REPLACE INTO ad_gate (id, url, version, updated_at, enabled) VALUES (1, ?, ?, ?, 1)",
        (url, version, int(time.time()))
    )
    cur.execute("DELETE FROM ad_passed WHERE version < ?", (version,))
    conn.commit()
    conn.close()
    return version


def set_ad_enabled(flag: bool) -> bool:
    """Majburiy reklamani yoqadi/o'chiradi (havola va versiya saqlanadi)."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("UPDATE ad_gate SET enabled = ? WHERE id = 1", (1 if flag else 0,))
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def has_passed_ad(user_id: int, version: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM ad_passed WHERE user_id = ? AND version = ?", (user_id, version))
    ok = cur.fetchone() is not None
    conn.close()
    return ok


def mark_ad_passed(user_id: int, version: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO ad_passed (user_id, version) VALUES (?, ?)", (user_id, version))
    conn.commit()
    conn.close()


def count_ad_passed(version: int) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM ad_passed WHERE version = ?", (version,))
    count = cur.fetchone()[0]
    conn.close()
    return count


# ============ KARTA ORQALI TO'LOV CHEKLARI ============
def create_payment_request(user_id: int, file_id: str, tier: int = 1, days: int = 30,
                           amount: int | None = None, discount_code: str | None = None,
                           discount_percent: int = 0) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO payment_requests "
        "(user_id, file_id, status, created_at, tier, days, amount, discount_code, discount_percent) "
        "VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?)",
        (user_id, file_id, int(time.time()), tier, int(days), amount, discount_code, int(discount_percent or 0))
    )
    req_id = cur.lastrowid
    conn.commit()
    conn.close()
    return req_id


def count_pending_requests(user_id: int = None) -> int:
    """Kutayotgan cheklar soni. user_id berilsa, faqat shu foydalanuvchining oxirgi 24 soatdagilari."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    if user_id is None:
        cur.execute("SELECT COUNT(*) FROM payment_requests WHERE status = 'pending'")
    else:
        cur.execute(
            "SELECT COUNT(*) FROM payment_requests WHERE status = 'pending' AND user_id = ? AND created_at > ?",
            (user_id, int(time.time()) - 86400)
        )
    count = cur.fetchone()[0]
    conn.close()
    return count


def count_approved_requests() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM payment_requests WHERE status = 'approved'")
    count = cur.fetchone()[0]
    conn.close()
    return count


def approve_payment_request(req_id: int, default_days: int = 30):
    """Chekni tasdiqlab, chekdagi muddatga Premiumni BITTA tranzaksiyada beradi.
    {'user_id', 'expires_at', 'tier', 'days'} qaytaradi; chek topilmasa yoki allaqachon ko'rib chiqilgan bo'lsa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = int(time.time())
    cur.execute(
        "UPDATE payment_requests SET status = 'approved', decided_at = ? WHERE id = ? AND status = 'pending'",
        (now, req_id)
    )
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute(
        "SELECT user_id, tier, COALESCE(days, ?), amount, discount_code, COALESCE(discount_percent, 0) "
        "FROM payment_requests WHERE id = ?",
        (default_days, req_id),
    )
    user_id, tier, days, amount, discount_code, discount_percent = cur.fetchone()
    days = int(days or default_days)
    new_expiry, new_tier = _apply_premium(cur, user_id, days, tier, now)
    if discount_percent and discount_percent > 0:
        cur.execute("UPDATE user_discounts SET used = 1 WHERE user_id = ? AND used = 0", (user_id,))
    conn.commit()
    conn.close()
    return {
        "user_id": user_id, "expires_at": new_expiry, "tier": new_tier, "days": days,
        "amount": amount, "discount_code": discount_code, "discount_percent": discount_percent,
    }


def reject_payment_request(req_id: int, status: str = "rejected"):
    """Chekni rad etadi. Foydalanuvchi ID sini qaytaradi; allaqachon ko'rib chiqilgan bo'lsa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "UPDATE payment_requests SET status = ?, decided_at = ? WHERE id = ? AND status = 'pending'",
        (status, int(time.time()), req_id)
    )
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute("SELECT user_id FROM payment_requests WHERE id = ?", (req_id,))
    user_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return user_id


def count_active_by_tier() -> dict:
    """{daraja: faol foydalanuvchilar soni}"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT tier, COUNT(*) FROM premium_users WHERE expires_at > ? GROUP BY tier",
        (int(time.time()),)
    )
    result = {row[0]: row[1] for row in cur.fetchall()}
    conn.close()
    return result


# ============ TAKLIFLAR (REFERAL) ============
def record_referral(user_id: int, referrer_id: int) -> bool:
    """Yangi foydalanuvchini taklif qiluvchiga bog'laydi (o'zini o'zi taklif qilib bo'lmaydi,
    taklif qiluvchi botdan foydalangan bo'lishi kerak)."""
    if user_id == referrer_id:
        return False
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM users WHERE user_id = ?", (referrer_id,))
    if cur.fetchone() is None:
        conn.close()
        return False
    cur.execute(
        "INSERT OR IGNORE INTO referrals (user_id, referrer_id, confirmed, created_at) VALUES (?, ?, 0, ?)",
        (user_id, referrer_id, int(time.time()))
    )
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def get_pending_referrer(user_id: int):
    """Hali tasdiqlanmagan taklif bo'lsa, taklif qiluvchi ID si; aks holda None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT referrer_id FROM referrals WHERE user_id = ? AND confirmed = 0", (user_id,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


def confirm_referral(user_id: int, tokens: int):
    """Taklifni tasdiqlaydi va taklif qiluvchiga `tokens` uzfilmtoken beradi (bitta tranzaksiyada).
    {'referrer_id', 'confirmed', 'balance'} qaytaradi; taklif topilmasa/allaqachon tasdiqlangan bo'lsa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = int(time.time())
    cur.execute(
        "UPDATE referrals SET confirmed = 1, confirmed_at = ? WHERE user_id = ? AND confirmed = 0",
        (now, user_id)
    )
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute("SELECT referrer_id FROM referrals WHERE user_id = ?", (user_id,))
    referrer_id = cur.fetchone()[0]
    balance = _add_tokens(cur, referrer_id, tokens, "referral", now)
    cur.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ? AND confirmed = 1", (referrer_id,))
    confirmed = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return {"referrer_id": referrer_id, "confirmed": confirmed, "balance": balance}


def get_referral_stats(referrer_id: int) -> dict:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*), COALESCE(SUM(confirmed), 0) FROM referrals WHERE referrer_id = ?", (referrer_id,)
    )
    invited, confirmed = cur.fetchone()
    conn.close()
    return {"invited": invited, "confirmed": confirmed}


# ============ REKLAMA TOPSHIRIG'I ============
def get_ad_task_settings():
    """{'url', 'version', 'active', 'updated_at'} yoki None (hech qachon qo'shilmagan bo'lsa)"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT url, version, active, updated_at FROM ad_task WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    if not row or not row[0]:
        return None
    return {"url": row[0], "version": row[1], "active": bool(row[2]), "updated_at": row[3]}


def get_ad_task():
    """Faol topshiriq yoki None"""
    task = get_ad_task_settings()
    return task if task and task["active"] else None


def set_ad_task(url: str) -> int:
    """Yangi topshiriq qo'shadi (versiya +1: hamma yangidan bajarishi mumkin)."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT version FROM ad_task WHERE id = 1")
    row = cur.fetchone()
    version = (row[0] if row else 0) + 1
    cur.execute(
        "INSERT OR REPLACE INTO ad_task (id, url, version, active, updated_at) VALUES (1, ?, ?, 1, ?)",
        (url, version, int(time.time()))
    )
    conn.commit()
    conn.close()
    return version


def deactivate_ad_task() -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("UPDATE ad_task SET active = 0 WHERE id = 1")
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def has_done_task(user_id: int, version: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM ad_task_done WHERE user_id = ? AND version = ?", (user_id, version))
    ok = cur.fetchone() is not None
    conn.close()
    return ok


def count_task_done(version: int) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM ad_task_done WHERE version = ?", (version,))
    count = cur.fetchone()[0]
    conn.close()
    return count


def complete_ad_task(user_id: int, version: int, tokens: int):
    """Topshiriqni bajarilgan deb belgilab, `tokens` uzfilmtoken beradi (bitta tranzaksiyada).
    Yangi balansni qaytaradi; bu topshiriq avval bajarilgan bo'lsa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO ad_task_done (user_id, version) VALUES (?, ?)", (user_id, version))
    if cur.rowcount == 0:
        conn.close()
        return None
    balance = _add_tokens(cur, user_id, tokens, "task", int(time.time()))
    conn.commit()
    conn.close()
    return balance


# ============ UZFILMTOKEN ============
def _add_tokens(cur, user_id: int, amount: int, reason: str, now: int) -> int:
    """Hamyonga token qo'shadi (tranzaksiya ichida chaqiriladi). Yangi balansni qaytaradi."""
    cur.execute(
        "INSERT INTO wallets (user_id, tokens) VALUES (?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET tokens = tokens + excluded.tokens",
        (user_id, amount)
    )
    cur.execute(
        "INSERT INTO token_log (user_id, delta, reason, created_at) VALUES (?, ?, ?, ?)",
        (user_id, amount, reason, now)
    )
    cur.execute("SELECT tokens FROM wallets WHERE user_id = ?", (user_id,))
    return cur.fetchone()[0]


def get_tokens(user_id: int) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT tokens FROM wallets WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else 0


def add_tokens(user_id: int, amount: int, reason: str = "admin") -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    balance = _add_tokens(cur, user_id, amount, reason, int(time.time()))
    conn.commit()
    conn.close()
    return balance


def get_total_tokens() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COALESCE(SUM(tokens), 0) FROM wallets")
    total = cur.fetchone()[0]
    conn.close()
    return total


def spend_tokens_for_premium(user_id: int, cost: int, days: int, tier: int,
                             consume_discount: bool = False):
    """Tokenlarni yechib, premiumni BITTA tranzaksiyada beradi/uzaytiradi.
    {'expires_at', 'tier', 'balance'} qaytaradi; token yetarli bo'lmasa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = int(time.time())
    cur.execute(
        "UPDATE wallets SET tokens = tokens - ? WHERE user_id = ? AND tokens >= ?",
        (cost, user_id, cost)
    )
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute(
        "INSERT INTO token_log (user_id, delta, reason, created_at) VALUES (?, ?, ?, ?)",
        (user_id, -cost, f"premium_tier_{tier}", now)
    )
    expiry, new_tier = _apply_premium(cur, user_id, days, tier, now)
    if consume_discount:
        cur.execute("UPDATE user_discounts SET used = 1 WHERE user_id = ? AND used = 0", (user_id,))
    cur.execute("SELECT tokens FROM wallets WHERE user_id = ?", (user_id,))
    balance = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return {"expires_at": expiry, "tier": new_tier, "balance": balance}


# ============ TAKLIF / SHIKOYAT / BUYURTMALAR ============
def create_request(user_id: int, kind: str, text: str) -> int:
    """kind: 'feedback' (taklif/shikoyat) yoki 'order' (premium kino buyurtmasi)"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO user_requests (user_id, kind, text, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
        (user_id, kind, text, int(time.time()))
    )
    req_id = cur.lastrowid
    conn.commit()
    conn.close()
    return req_id


def finish_request(req_id: int):
    """Buyurtmani bajarilgan deb belgilaydi. Foydalanuvchi ID sini qaytaradi;
    allaqachon bajarilgan yoki topilmasa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("UPDATE user_requests SET status = 'done' WHERE id = ? AND status = 'pending'", (req_id,))
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute("SELECT user_id FROM user_requests WHERE id = ?", (req_id,))
    user_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return user_id


def count_pending_orders() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM user_requests WHERE kind = 'order' AND status = 'pending'")
    count = cur.fetchone()[0]
    conn.close()
    return count


# ============ MANBALAR (INSTAGRAM VA BOSHQALAR) ============
def record_source(user_id: int, source: str) -> bool:
    """Yangi foydalanuvchining manbasini yozadi (bir marta)."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO user_sources (user_id, source, created_at, passed) VALUES (?, ?, ?, 0)",
        (user_id, source, int(time.time()))
    )
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok


def has_unpassed_source(user_id: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM user_sources WHERE user_id = ? AND passed = 0", (user_id,))
    ok = cur.fetchone() is not None
    conn.close()
    return ok


def mark_source_passed(user_id: int):
    """Foydalanuvchi kanallar va majburiy reklamadan o'tganini belgilaydi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("UPDATE user_sources SET passed = 1 WHERE user_id = ? AND passed = 0", (user_id,))
    conn.commit()
    conn.close()


def get_source_stats():
    """Har bir manba bo'yicha: qo'shilgan, to'liq o'tgan, faol (bloklamagan), hozir premium, 24 soatda."""
    now = int(time.time())
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT s.source,
               COUNT(*) AS joined,
               COALESCE(SUM(s.passed), 0) AS passed,
               SUM(CASE WHEN u.user_id IS NOT NULL THEN 1 ELSE 0 END) AS active,
               SUM(CASE WHEN p.user_id IS NOT NULL THEN 1 ELSE 0 END) AS premium,
               SUM(CASE WHEN s.created_at > ? THEN 1 ELSE 0 END) AS last_day
        FROM user_sources s
        LEFT JOIN users u ON u.user_id = s.user_id
        LEFT JOIN premium_users p ON p.user_id = s.user_id AND p.expires_at > ?
        GROUP BY s.source
        ORDER BY joined DESC
        """,
        (now - 86400, now)
    )
    rows = cur.fetchall()
    conn.close()
    return [
        {"source": r[0], "joined": r[1], "passed": r[2], "active": r[3], "premium": r[4], "last_day": r[5]}
        for r in rows
    ]


def count_users_without_source() -> int:
    """Manba havolasisiz kirgan (eski yoki oddiy havola) faol foydalanuvchilar soni"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users WHERE user_id NOT IN (SELECT user_id FROM user_sources)")
    count = cur.fetchone()[0]
    conn.close()
    return count


# ============ E'LON (KINO REKLAMA) KANALLARI ============
def add_announce_channel(chat_id: int, username: str | None, title: str, url: str | None = None) -> int:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO announce_channels (chat_id, username, title, url, added_at) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET "
        "username = excluded.username, title = excluded.title, url = COALESCE(excluded.url, announce_channels.url)",
        (int(chat_id), username, (title or str(chat_id)).strip()[:100], url, int(time.time())),
    )
    cur.execute("SELECT id FROM announce_channels WHERE chat_id = ?", (int(chat_id),))
    cid = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return cid


def list_announce_channels() -> list[dict]:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT id, chat_id, username, title, url, added_at FROM announce_channels ORDER BY id ASC")
    rows = cur.fetchall()
    conn.close()
    return [
        {"id": r[0], "chat_id": r[1], "username": r[2], "title": r[3], "url": r[4], "added_at": r[5]}
        for r in rows
    ]


def get_announce_channel(channel_id: int) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT id, chat_id, username, title, url, added_at FROM announce_channels WHERE id = ?", (int(channel_id),))
    r = cur.fetchone()
    conn.close()
    if not r:
        return None
    return {"id": r[0], "chat_id": r[1], "username": r[2], "title": r[3], "url": r[4], "added_at": r[5]}


def delete_announce_channel(channel_id: int) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM announce_channels WHERE id = ?", (int(channel_id),))
    removed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return removed


# ============ HOMIY KANALLAR / GURUHLAR ============
def _sponsor_dict(row):
    return {"id": row[0], "chat_id": row[1], "username": row[2], "title": row[3], "url": row[4],
            "target": row[5], "active": bool(row[6]), "added_at": row[7], "finished_at": row[8]}


_SPONSOR_COLS = "id, chat_id, username, title, url, target, active, added_at, finished_at"


def add_sponsor(chat_id: int, username, title: str, url: str, target: int) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO sponsors (chat_id, username, title, url, target, active, added_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
        (chat_id, username, title, url, target, int(time.time()))
    )
    sponsor_id = cur.lastrowid
    conn.commit()
    conn.close()
    return sponsor_id


def get_active_sponsors():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(f"SELECT {_SPONSOR_COLS} FROM sponsors WHERE active = 1 ORDER BY id")
    rows = [_sponsor_dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def get_recent_finished_sponsors(limit: int = 5):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(f"SELECT {_SPONSOR_COLS} FROM sponsors WHERE active = 0 ORDER BY id DESC LIMIT ?", (limit,))
    rows = [_sponsor_dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def get_sponsor(sponsor_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(f"SELECT {_SPONSOR_COLS} FROM sponsors WHERE id = ?", (sponsor_id,))
    row = cur.fetchone()
    conn.close()
    return _sponsor_dict(row) if row else None


def find_active_sponsor_by_chat(chat_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(f"SELECT {_SPONSOR_COLS} FROM sponsors WHERE chat_id = ? AND active = 1", (chat_id,))
    row = cur.fetchone()
    conn.close()
    return _sponsor_dict(row) if row else None


def deactivate_sponsor(sponsor_id: int) -> bool:
    """Homiyni majburiy obunadan olib tashlaydi (statistika saqlanadi)."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "UPDATE sponsors SET active = 0, finished_at = ? WHERE id = ? AND active = 1",
        (int(time.time()), sponsor_id)
    )
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


def record_sponsor_seen(sponsor_id: int, user_id: int, is_member: bool):
    """Foydalanuvchining homiy kanalga a'zoligini qayd qiladi.
    - Birinchi tekshiruvda a'zo bo'lsa: «oldindan a'zo» (hisobga olinmaydi).
    - Birinchi tekshiruvda a'zo bo'lmagan, keyin a'zo bo'lsa: «bot orqali obuna bo'ldi» (bir marta hisoblanadi).
    Yangi obuna hisoblansa {'joined_total', 'target', 'finished'} qaytaradi, aks holda None.
    Maqsad (target) bajarilsa, homiy avtomatik o'chiriladi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = int(time.time())
    cur.execute(
        "SELECT first_status, joined FROM sponsor_users WHERE sponsor_id = ? AND user_id = ?",
        (sponsor_id, user_id)
    )
    row = cur.fetchone()
    if row is None:
        cur.execute(
            "INSERT INTO sponsor_users (sponsor_id, user_id, first_status, joined, first_seen) VALUES (?, ?, ?, 0, ?)",
            (sponsor_id, user_id, "member" if is_member else "not_member", now)
        )
        conn.commit()
        conn.close()
        return None
    if row[0] == "not_member" and row[1] == 0 and is_member:
        cur.execute(
            "UPDATE sponsor_users SET joined = 1, joined_at = ? WHERE sponsor_id = ? AND user_id = ?",
            (now, sponsor_id, user_id)
        )
        cur.execute("SELECT COUNT(*) FROM sponsor_users WHERE sponsor_id = ? AND joined = 1", (sponsor_id,))
        total = cur.fetchone()[0]
        cur.execute("SELECT target FROM sponsors WHERE id = ?", (sponsor_id,))
        target = cur.fetchone()[0]
        finished = False
        if target > 0 and total >= target:
            cur.execute(
                "UPDATE sponsors SET active = 0, finished_at = ? WHERE id = ? AND active = 1", (now, sponsor_id)
            )
            finished = cur.rowcount > 0
        conn.commit()
        conn.close()
        return {"joined_total": total, "target": target, "finished": finished}
    conn.close()
    return None


def record_sponsor_join_request(sponsor_id: int, user_id: int):
    """Yopiq homiy kanalga kirish so'rovi (join request) yuborilganini saqlaydi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO sponsor_join_requests (sponsor_id, user_id, requested_at) VALUES (?, ?, ?)",
        (sponsor_id, user_id, int(time.time())),
    )
    conn.commit()
    conn.close()


def has_sponsor_join_request(sponsor_id: int, user_id: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM sponsor_join_requests WHERE sponsor_id = ? AND user_id = ?",
        (sponsor_id, user_id),
    )
    found = cur.fetchone() is not None
    conn.close()
    return found


def get_sponsor_stats(sponsor_id: int) -> dict:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*), COALESCE(SUM(first_status = 'member'), 0), COALESCE(SUM(joined), 0) "
        "FROM sponsor_users WHERE sponsor_id = ?",
        (sponsor_id,)
    )
    seen, already, joined = cur.fetchone()
    conn.close()
    return {"seen": seen, "already": already, "joined": joined, "pending": seen - already - joined}


# ============ QIDIRUV, KATALOG VA SEVIMLILAR ============


def _content_row_to_dict(kind: str, code: str, info: str, premium_level: int, poster_file_id: str) -> dict:
    return {
        "kind": kind,
        "code": code,
        "title": extract_title(info, code),
        "info": info,
        "premium_level": premium_level,
        "poster_file_id": poster_file_id,
    }


def search_content(query: str, limit: int = 30) -> list:
    """Kino va seriallarni nomi/tavsifi yoki kodi bo'yicha qidiradi (lotin/kirill va xatoga chidamli)."""
    q_raw = (query or "").strip()
    q = q_raw.casefold()
    q_norm = normalize_search_text(q_raw)
    if not q:
        return []
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 'movie', code, info, premium_level, poster_file_id, rowid FROM movies")
    rows = cur.fetchall()
    cur.execute("SELECT 'series', code, info, premium_level, poster_file_id, rowid FROM series")
    rows.extend(cur.fetchall())
    conn.close()

    title_matches = []
    body_matches = []
    fuzzy_candidates = []
    for kind, code, info, level, poster_id, rowid in rows:
        item = _content_row_to_dict(kind, code, info, level, poster_id)
        title_cf = item["title"].casefold()
        title_norm = normalize_search_text(item["title"])
        info_norm = normalize_search_text(strip_html(info))

        if q == code.casefold() or q in title_cf or (q_norm and q_norm in title_norm):
            title_matches.append((rowid, item))
        elif q in strip_html(info).casefold() or (q_norm and q_norm in info_norm):
            body_matches.append((rowid, item))
        elif len(q_norm) >= 3 and title_norm:
            ratio = SequenceMatcher(None, q_norm, title_norm).ratio()
            # Qisqa so'zli qidiruv uchun so'zma-so'z ham tekshiramiz
            best_word = max((SequenceMatcher(None, q_norm, w).ratio() for w in title_norm.split()), default=0.0)
            score = max(ratio, best_word)
            if score >= 0.65:
                fuzzy_candidates.append((score, rowid, item))

    title_matches.sort(key=lambda pair: pair[0], reverse=True)
    body_matches.sort(key=lambda pair: pair[0], reverse=True)
    combined = [item for _, item in title_matches] + [item for _, item in body_matches]
    if not combined and fuzzy_candidates:
        fuzzy_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        combined = [x[2] for x in fuzzy_candidates]
    return combined[:limit]


def get_latest_content(limit: int = 8, offset: int = 0) -> dict:
    """Oxirgi qo'shilgan kino va seriallarni sahifalab qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT (SELECT COUNT(*) FROM movies) + (SELECT COUNT(*) FROM series)")
    total = cur.fetchone()[0]
    cur.execute(
        "SELECT kind, code, info, premium_level, poster_file_id FROM ("
        "  SELECT 'movie' AS kind, code, info, premium_level, poster_file_id, added_date, rowid AS rid FROM movies "
        "  UNION ALL "
        "  SELECT 'series' AS kind, code, info, premium_level, poster_file_id, added_date, rowid AS rid FROM series"
        ") ORDER BY added_date DESC, rid DESC LIMIT ? OFFSET ?",
        (limit, offset)
    )
    rows = cur.fetchall()
    conn.close()
    items = [_content_row_to_dict(k, c, info, lvl, p) for k, c, info, lvl, p in rows]
    return {"items": items, "total": total}


def get_catalog_snapshot(limit: int = 120) -> list[dict]:
    """AI Kino-Maslahatchi uchun mavjud katalogning ixcham ro'yxatini qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT kind, code, title, year, genres, language, rating_imdb, duration_min, "
        "premium_level, views, info FROM ("
        "  SELECT 'movie' AS kind, code, title, year, genres, language, rating_imdb, duration_min, "
        "         premium_level, views, info, rowid AS rid FROM movies "
        "  UNION ALL "
        "  SELECT 'series' AS kind, code, title, year, genres, language, rating_imdb, duration_min, "
        "         premium_level, views, info, rowid AS rid FROM series"
        ") ORDER BY views DESC, rid DESC LIMIT ?",
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()
    out = []
    for kind, code, title, year, genres, language, rating_imdb, duration_min, level, views, info in rows:
        plain = strip_html(info or "")
        # Footer va ko'p bo'shliqlarni qisqartiramiz
        plain = re.sub(r"\s+", " ", plain).strip()
        out.append({
            "kind": kind,
            "code": str(code),
            "title": title or extract_title(info or "", str(code)),
            "year": year,
            "genres": genres,
            "language": language,
            "rating_imdb": rating_imdb,
            "duration_min": duration_min,
            "premium_level": level or 0,
            "views": views or 0,
            "summary": plain[:180],
        })
    return out


# ============ KO'RISHLAR, ESLATMA VA TAHRIRLASH ============
_ALLOWED_EDIT_FIELDS = {
    "movie": {
        "info", "poster_file_id", "video_file_id", "hd_video_file_id",
        "trailer_video_file_id", "trailer_url",
        "title", "year", "genres", "language", "rating_imdb",
        "country", "duration_min", "tmdb_id", "backdrop_url", "cast_names", "director", "imdb_id",
    },
    "series": {
        "info", "poster_file_id",
        "trailer_video_file_id", "trailer_url",
        "title", "year", "genres", "language", "rating_imdb",
        "country", "duration_min", "tmdb_id", "backdrop_url", "cast_names", "director", "imdb_id",
    },
}


def increment_views(kind: str, code: str):
    """Kino yoki serial ko'rishlar sonini 1 taga oshiradi."""
    table = "movies" if kind == "movie" else "series"
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"UPDATE {table} SET views = views + 1 WHERE code = ?", (code,))
    conn.commit()
    conn.close()


def get_top_content(limit: int = 8, offset: int = 0) -> dict:
    """Eng ko'p ko'rilgan kino va seriallarni sahifalab qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT (SELECT COUNT(*) FROM movies) + (SELECT COUNT(*) FROM series)")
    total = cur.fetchone()[0]
    cur.execute(
        "SELECT kind, code, info, premium_level, poster_file_id, views FROM ("
        "  SELECT 'movie' AS kind, code, info, premium_level, poster_file_id, views, rowid AS rid FROM movies "
        "  UNION ALL "
        "  SELECT 'series' AS kind, code, info, premium_level, poster_file_id, views, rowid AS rid FROM series"
        ") ORDER BY views DESC, rid DESC LIMIT ? OFFSET ?",
        (limit, offset)
    )
    rows = cur.fetchall()
    conn.close()
    items = []
    for k, c, info, lvl, p, views in rows:
        item = _content_row_to_dict(k, c, info, lvl, p)
        item["views"] = views
        items.append(item)
    return {"items": items, "total": total}


def update_content_field(kind: str, code: str, field: str, value) -> bool:
    """Kino yoki serialning ruxsat etilgan maydonini yangilaydi."""
    if field not in _ALLOWED_EDIT_FIELDS.get(kind, ()):
        return False
    table = "movies" if kind == "movie" else "series"
    conn = connect()
    cur = conn.cursor()
    cur.execute(f"UPDATE {table} SET {field} = ? WHERE code = ?", (value, code))
    updated = cur.rowcount > 0
    if updated and field == "info":
        meta = parse_info_metadata(value, code)
        cur.execute(
            f"UPDATE {table} SET title = ?, year = COALESCE(?, year), genres = COALESCE(?, genres), "
            f"language = COALESCE(?, language), rating_imdb = COALESCE(?, rating_imdb) WHERE code = ?",
            (meta["title"], meta["year"], meta["genres"], meta["language"], meta["rating_imdb"], code),
        )
    conn.commit()
    conn.close()
    return updated


def apply_tmdb_to_content(kind: str, code: str, info: str, meta: dict | None = None,
                          poster_file_id: str | None = None) -> bool:
    """Mavjud kino yoki serialni TMDB ma'lumotlari bilan yangilaydi (yuklangan qisqa videoni saqlab qoladi)."""
    if kind not in ("movie", "series"):
        return False
    table = "movies" if kind == "movie" else "series"
    parsed = parse_info_metadata(info, code)
    if meta:
        parsed.update({k: v for k, v in meta.items() if v is not None})
    conn = connect()
    cur = conn.cursor()
    if poster_file_id:
        cur.execute(
            f"UPDATE {table} SET info = ?, poster_file_id = ?, "
            f"title = ?, year = COALESCE(?, year), genres = COALESCE(?, genres), "
            f"country = COALESCE(?, country), language = COALESCE(?, language), "
            f"rating_imdb = COALESCE(?, rating_imdb), duration_min = COALESCE(?, duration_min), "
            f"trailer_url = COALESCE(?, trailer_url), tmdb_id = COALESCE(?, tmdb_id), "
            f"backdrop_url = COALESCE(?, backdrop_url), cast_names = COALESCE(?, cast_names), "
            f"director = COALESCE(?, director), imdb_id = COALESCE(?, imdb_id) "
            f"WHERE code = ?",
            (
                info, poster_file_id,
                parsed["title"], parsed["year"], parsed["genres"],
                parsed["country"], parsed["language"],
                parsed["rating_imdb"], parsed["duration_min"],
                parsed.get("trailer_url"), parsed.get("tmdb_id"),
                parsed.get("backdrop_url"), parsed.get("cast_names"),
                parsed.get("director"), parsed.get("imdb_id"),
                code,
            ),
        )
    else:
        cur.execute(
            f"UPDATE {table} SET info = ?, "
            f"title = ?, year = COALESCE(?, year), genres = COALESCE(?, genres), "
            f"country = COALESCE(?, country), language = COALESCE(?, language), "
            f"rating_imdb = COALESCE(?, rating_imdb), duration_min = COALESCE(?, duration_min), "
            f"trailer_url = COALESCE(?, trailer_url), tmdb_id = COALESCE(?, tmdb_id), "
            f"backdrop_url = COALESCE(?, backdrop_url), cast_names = COALESCE(?, cast_names), "
            f"director = COALESCE(?, director), imdb_id = COALESCE(?, imdb_id) "
            f"WHERE code = ?",
            (
                info,
                parsed["title"], parsed["year"], parsed["genres"],
                parsed["country"], parsed["language"],
                parsed["rating_imdb"], parsed["duration_min"],
                parsed.get("trailer_url"), parsed.get("tmdb_id"),
                parsed.get("backdrop_url"), parsed.get("cast_names"),
                parsed.get("director"), parsed.get("imdb_id"),
                code,
            ),
        )
    updated = cur.rowcount > 0
    conn.commit()
    conn.close()
    return updated


def get_expiring_premium_users(within_seconds: int = 48 * 3600) -> list:
    """Muddati `within_seconds` ichida tugaydigan va hali eslatilmagan foydalanuvchilarni qaytaradi."""
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, expires_at, tier FROM premium_users "
        "WHERE expires_at > ? AND expires_at <= ? AND reminded_expiry < expires_at",
        (now, now + within_seconds)
    )
    rows = cur.fetchall()
    conn.close()
    return [{"user_id": r[0], "expires_at": r[1], "tier": r[2]} for r in rows]


def mark_premium_reminded(user_id: int, expires_at: int):
    """Foydalanuvchiga joriy muddat bo'yicha eslatma yuborilganini belgilaydi."""
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "UPDATE premium_users SET reminded_expiry = ? WHERE user_id = ? AND reminded_expiry < ?",
        (expires_at, user_id, expires_at)
    )
    conn.commit()
    conn.close()


def get_random_content():
    """Tasodifiy bitta kino yoki serialni qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT kind, code, info, premium_level, poster_file_id FROM ("
        "  SELECT 'movie' AS kind, code, info, premium_level, poster_file_id FROM movies "
        "  UNION ALL "
        "  SELECT 'series' AS kind, code, info, premium_level, poster_file_id FROM series"
        ") ORDER BY RANDOM() LIMIT 1"
    )
    row = cur.fetchone()
    conn.close()
    if row:
        return _content_row_to_dict(*row)
    return None


def is_favorite(user_id: int, kind: str, code: str) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM favorites WHERE user_id = ? AND kind = ? AND code = ?", (user_id, kind, code))
    found = cur.fetchone() is not None
    conn.close()
    return found


def toggle_favorite(user_id: int, kind: str, code: str) -> bool:
    """Sevimlilarga qo'shadi yoki olib tashlaydi. Qo'shilgan bo'lsa True qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM favorites WHERE user_id = ? AND kind = ? AND code = ?", (user_id, kind, code))
    if cur.fetchone():
        cur.execute("DELETE FROM favorites WHERE user_id = ? AND kind = ? AND code = ?", (user_id, kind, code))
        added = False
    else:
        cur.execute(
            "INSERT INTO favorites (user_id, kind, code, added_at) VALUES (?, ?, ?, ?)",
            (user_id, kind, code, int(time.time()))
        )
        added = True
    conn.commit()
    conn.close()
    return added


def get_favorites(user_id: int, limit: int = 8, offset: int = 0) -> dict:
    """Foydalanuvchining sevimli kino va seriallarini sahifalab qaytaradi."""
    conn = connect()
    cur = conn.cursor()
    base_sql = (
        "SELECT 'movie' AS kind, m.code, m.info, m.premium_level, m.poster_file_id, f.added_at "
        "FROM favorites f JOIN movies m ON f.kind = 'movie' AND f.code = m.code WHERE f.user_id = ? "
        "UNION ALL "
        "SELECT 'series' AS kind, s.code, s.info, s.premium_level, s.poster_file_id, f.added_at "
        "FROM favorites f JOIN series s ON f.kind = 'series' AND f.code = s.code WHERE f.user_id = ?"
    )
    cur.execute(f"SELECT COUNT(*) FROM ({base_sql})", (user_id, user_id))
    total = cur.fetchone()[0]
    cur.execute(
        f"SELECT kind, code, info, premium_level, poster_file_id FROM ({base_sql}) "
        "ORDER BY added_at DESC LIMIT ? OFFSET ?",
        (user_id, user_id, limit, offset)
    )
    rows = cur.fetchall()
    conn.close()
    items = [_content_row_to_dict(k, c, info, lvl, p) for k, c, info, lvl, p in rows]
    return {"items": items, "total": total}


# ============ 1-BOSQICH: KO'RISH TARIXI, BAHOLAR, FILTR VA TAVSIYALAR ============
def record_watch(user_id: int, kind: str, code: str, season: int = 0, episode: int = 0):
    return _eng.record_watch(connect, user_id, kind, code, season, episode)


def get_last_watched(user_id: int) -> dict | None:
    return _eng.get_last_watched(connect, user_id)


def get_last_watched_for_series(user_id: int, code: str) -> dict | None:
    return _eng.get_last_watched_for_series(connect, user_id, code)


def get_watch_history(user_id: int, limit: int = 8, offset: int = 0) -> dict:
    return _eng.get_watch_history(connect, user_id, limit, offset)


def set_rating(user_id: int, kind: str, code: str, score: int) -> dict:
    return _eng.set_rating(connect, user_id, kind, code, score)


def get_rating_stats(kind: str, code: str, user_id: int | None = None) -> dict:
    return _eng.get_rating_stats(connect, kind, code, user_id)


def toggle_content_subscription(user_id: int, kind: str, code: str) -> bool:
    return _eng.toggle_content_subscription(connect, user_id, kind, code)


def is_content_subscribed(user_id: int, kind: str, code: str) -> bool:
    return _eng.is_content_subscribed(connect, user_id, kind, code)


def get_content_subscribers(kind: str, code: str) -> list[int]:
    return _eng.get_content_subscribers(connect, kind, code)


def get_adjacent_episodes(code: str, season: int, episode: int) -> dict:
    return _eng.get_adjacent_episodes(connect, code, season, episode)


def filter_content(kind: str = "all", genre: str = "all", year_bucket: str = "all",
                   lang: str = "all", min_rating: float = 0.0, sort: str = "latest",
                   limit: int = 8, offset: int = 0) -> dict:
    return _eng.filter_content(connect, kind, genre, year_bucket, lang, min_rating, sort, limit, offset)


def get_similar_content(kind: str, code: str, limit: int = 6) -> list[dict]:
    return _eng.get_similar_content(connect, kind, code, limit)


def get_mood_recommendations(mood: str, kind: str = "all", limit: int = 3) -> list[dict]:
    return _eng.get_mood_recommendations(connect, mood, kind, limit)


def get_user_profile_stats(user_id: int) -> dict:
    return _eng.get_user_profile_stats(connect, user_id)


# ============ 2-BOSQICH: KINO VIKTORINA, STREAK VA SHARHLAR ============
def add_quiz_question(question_text: str, options: list[str], correct_index: int,
                      photo_file_id: str | None = None, movie_code: str | None = None) -> int:
    return _quiz.add_quiz_question(connect, question_text, options, correct_index, photo_file_id, movie_code)


def count_active_quizzes() -> int:
    return _quiz.count_active_quizzes(connect)


def get_next_quiz_for_user(user_id: int) -> dict | None:
    return _quiz.get_next_quiz_for_user(connect, user_id)


def submit_quiz_answer(user_id: int, question_id: int, selected_index: int,
                       reward_tokens: int = 1, streak_bonus: int = 2,
                       daily_source_limit: int | None = None,
                       daily_token_cap: int | None = None) -> dict | None:
    return _quiz.submit_quiz_answer(
        connect, add_tokens, user_id, question_id, selected_index,
        reward_tokens, streak_bonus,
        daily_source_limit=daily_source_limit,
        daily_token_cap=daily_token_cap,
    )


def get_user_quiz_stats(user_id: int) -> dict:
    return _quiz.get_user_quiz_stats(connect, user_id)


def get_quiz_leaderboard(limit: int = 10) -> list[dict]:
    return _quiz.get_quiz_leaderboard(connect, limit)


def save_review(user_id: int, kind: str, code: str, review: str) -> bool:
    return _quiz.save_review(connect, user_id, kind, code, review)


def get_reviews(kind: str, code: str, limit: int = 10) -> list[dict]:
    return _quiz.get_reviews(connect, kind, code, limit)


def count_reviews(kind: str, code: str) -> int:
    return _quiz.count_reviews(connect, kind, code)


# ============ 3-BOSQICH: O'YINLAR MARKAZI, XP VA DUELLAR ============
def get_rank_info(xp: int) -> dict:
    return _games.get_rank_info(xp)


def add_xp(user_id: int, amount: int, win_delta: int = 0, duel_delta: int = 0) -> dict:
    return _games.add_xp(connect, user_id, amount, win_delta, duel_delta)


def get_user_game_profile(user_id: int) -> dict:
    return _games.get_user_game_profile(connect, user_id)


def get_daily_usage(user_id: int, kind: str) -> int:
    return _games.get_daily_usage(connect, user_id, kind)


def consume_daily_limit(user_id: int, kind: str, limit: int) -> tuple[bool, int]:
    return _games.consume_daily_limit(connect, user_id, kind, limit)


def get_group_cooldown_left(chat_id: int, cooldown_seconds: int) -> int:
    return _games.get_group_cooldown_left(connect, chat_id, cooldown_seconds)


def add_emoji_puzzle(emojis: str, options: list[str], correct_index: int,
                     movie_code: str | None = None) -> int:
    return _games.add_emoji_puzzle(connect, emojis, options, correct_index, movie_code)


def get_next_emoji_puzzle(user_id: int) -> dict | None:
    return _games.get_next_emoji_puzzle(connect, user_id)


def submit_emoji_answer(user_id: int, puzzle_id: int, selected_index: int,
                        reward_tokens: int = 1, xp_reward: int = 15,
                        daily_source_limit: int | None = None,
                        daily_token_cap: int | None = None) -> dict | None:
    return _games.submit_emoji_answer(
        connect, add_tokens, user_id, puzzle_id, selected_index,
        reward_tokens, xp_reward,
        daily_source_limit=daily_source_limit,
        daily_token_cap=daily_token_cap,
    )


def open_lucky_box(user_id: int, premium_tier: int, box_limit: int,
                   xp_reward: int = 10, rng=None,
                   daily_token_cap: int | None = None) -> dict | None:
    return _games.open_lucky_box(
        connect, add_tokens, grant_premium, user_id, premium_tier, box_limit,
        xp_reward, rng=rng, daily_token_cap=daily_token_cap,
    )


def create_duel(creator_id: int, count: int = 5) -> dict | None:
    return _games.create_duel(connect, creator_id, count)


def get_duel(code: str) -> dict | None:
    return _games.get_duel(connect, code)


def join_duel(code: str, user_id: int) -> dict | None:
    return _games.join_duel(connect, code, user_id)


def get_duel_question(duel: dict, user_id: int) -> dict | None:
    return _games.get_duel_question(connect, duel, user_id)


def submit_duel_answer(code: str, user_id: int, selected_index: int,
                       win_tokens: int = 3, xp_win: int = 40,
                       draw_tokens: int = 1,
                       daily_source_limit: int | None = None,
                       daily_token_cap: int | None = None) -> dict | None:
    return _games.submit_duel_answer(
        connect, add_tokens, code, user_id, selected_index, win_tokens, xp_win,
        draw_tokens=draw_tokens, daily_source_limit=daily_source_limit,
        daily_token_cap=daily_token_cap,
    )


def start_group_question(chat_id: int) -> dict | None:
    return _games.start_group_question(connect, chat_id)


def answer_group_question(chat_id: int, user_id: int, full_name: str, selected_index: int,
                          reward_tokens: int = 1, xp_reward: int = 15,
                          daily_source_limit: int | None = None,
                          daily_token_cap: int | None = None) -> dict:
    return _games.answer_group_question(
        connect, add_tokens, chat_id, user_id, full_name, selected_index,
        reward_tokens, xp_reward, daily_source_limit=daily_source_limit,
        daily_token_cap=daily_token_cap,
    )


def get_group_leaderboard(chat_id: int, limit: int = 10) -> list[dict]:
    return _games.get_group_leaderboard(connect, chat_id, limit)


def get_global_xp_leaderboard(limit: int = 10) -> list[dict]:
    return _games.get_global_xp_leaderboard(connect, limit)


# ============ PROMOKODLAR, SOVG'A VA TELEGRAM STARS ============
def calc_discounted_price(amount: int, percent: int, minimum: int = 1) -> int:
    return _prem.calc_discounted_price(amount, percent, minimum)


def create_promo_code(code: str, days: int = 0, tokens: int = 0,
                      max_uses: int = 1, expires_at: int | None = None,
                      discount_percent: int = 0) -> str | None:
    return _prem.create_promo_code(
        connect, code, days, tokens, max_uses, expires_at,
        discount_percent=discount_percent,
    )


def list_promo_codes(limit: int = 20) -> list[dict]:
    return _prem.list_promo_codes(connect, limit)


def delete_promo_code(code: str) -> bool:
    return _prem.delete_promo_code(connect, code)


def get_active_discount(user_id: int) -> dict | None:
    return _prem.get_active_discount(connect, user_id)


def consume_active_discount(user_id: int) -> bool:
    return _prem.consume_active_discount(connect, user_id)


def redeem_promo_code(user_id: int, code: str) -> dict:
    return _prem.redeem_promo_code(connect, _add_tokens, _apply_premium, user_id, code)


def gift_tokens_as_premium(sender_id: int, recipient_id: int, cost: int, days: int) -> dict:
    return _prem.gift_tokens_as_premium(connect, _apply_premium, sender_id, recipient_id, cost, days)


def record_stars_payment(charge_id: str, user_id: int, stars_amount: int, days: int) -> dict | None:
    return _prem.record_stars_payment(connect, _apply_premium, charge_id, user_id, stars_amount, days)


# ============ 5-BOSQICH: REAKSIYA VA KINO BATTLE ============
def toggle_episode_reaction(user_id: int, code: str, season: int, episode: int, value: int) -> dict:
    return _eng.toggle_episode_reaction(connect, user_id, code, season, episode, value)


def get_episode_reactions(code: str, season: int, episode: int) -> dict:
    return _eng.get_episode_reactions(connect, code, season, episode)


def create_battle(title_a: str, title_b: str, code_a: str | None = None, code_b: str | None = None) -> int:
    return _games.create_battle(connect, title_a, title_b, code_a, code_b)


def list_active_battles(limit: int = 10) -> list[dict]:
    return _games.list_active_battles(connect, limit)


def get_next_battle_for_user(user_id: int) -> dict | None:
    return _games.get_next_battle_for_user(connect, user_id)


def vote_battle(user_id: int, battle_id: int, choice: str, xp_reward: int = 5) -> dict | None:
    return _games.vote_battle(connect, user_id, battle_id, choice, xp_reward)


def delete_battle(battle_id: int) -> bool:
    return _games.delete_battle(connect, battle_id)


# ============ BOT SOZLAMALARI VA KUNLIK AI TAVSIYA JURNALI ============
def get_bot_setting(key: str, default: str | None = None) -> str | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT value FROM bot_settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else default


def set_bot_setting(key: str, value: str):
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO bot_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    conn.commit()
    conn.close()


def is_daily_digest_enabled(default: bool = True) -> bool:
    val = get_bot_setting("daily_digest_enabled")
    if val is None:
        return default
    return str(val).strip().lower() not in ("0", "false", "no", "off")


def set_daily_digest_enabled(enabled: bool):
    set_bot_setting("daily_digest_enabled", "1" if enabled else "0")


def has_daily_digest_sent(day_key: str) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM daily_digest_log WHERE day_key = ?", (day_key,))
    found = cur.fetchone() is not None
    conn.close()
    return found


def record_daily_digest(day_key: str, code: str, is_special: bool,
                        sent_users: int = 0, failed_users: int = 0,
                        sent_channels: int = 0):
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO daily_digest_log "
        "(day_key, code, is_special, sent_users, failed_users, sent_channels, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (day_key, str(code or ""), 1 if is_special else 0,
         int(sent_users), int(failed_users), int(sent_channels), int(time.time())),
    )
    conn.commit()
    conn.close()


def get_recent_digest_codes(days: int = 14) -> set[str]:
    cutoff = int(time.time()) - max(1, int(days)) * 86400
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT code FROM daily_digest_log WHERE created_at >= ? AND code IS NOT NULL AND code != ''",
        (cutoff,),
    )
    codes = {str(r[0]) for r in cur.fetchall()}
    conn.close()
    return codes


def get_all_content_for_sitemap(limit: int = 50000) -> list[dict]:
    """SEO sitemap.xml uchun barcha kino va seriallarning ixcham ro'yxati."""
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT kind, code, title, year, info, added_date FROM ("
        "  SELECT 'movie' AS kind, code, title, year, info, added_date, rowid AS rid FROM movies "
        "  UNION ALL "
        "  SELECT 'series' AS kind, code, title, year, info, added_date, rowid AS rid FROM series"
        ") ORDER BY added_date DESC, rid DESC LIMIT ?",
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "kind": k,
            "code": str(c),
            "title": t or extract_title(info or "", str(c)),
            "year": y,
            "added_date": str(d or ""),
        }
        for k, c, t, y, info, d in rows
    ]
