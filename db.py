import sqlite3
import os
import time

DB_NAME = os.getenv("DB_PATH", "uzfilm_unified.db")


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
    conn.commit()
    conn.close()


# ============ FILMLAR ============
def add_movie(code: str, poster_file_id: str, video_file_id: str, info: str, is_premium: bool = False):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO movies (code, poster_file_id, video_file_id, info, is_premium) VALUES (?, ?, ?, ?, ?)",
        (code, poster_file_id, video_file_id, info, 1 if is_premium else 0)
    )
    conn.commit()
    conn.close()


def get_movie(code: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT code, poster_file_id, video_file_id, info, is_premium FROM movies WHERE code = ?", (code,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"code": row[0], "poster_file_id": row[1], "video_file_id": row[2], "info": row[3],
                "is_premium": bool(row[4])}
    return None


def delete_movie(code: str) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM movies WHERE code = ?", (code,))
    deleted = cur.rowcount > 0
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


# ============ SERIALLAR ============
def add_series(code: str, poster_file_id: str, info: str, seasons_count: int, is_premium: bool = False):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO series (code, poster_file_id, info, seasons_count, is_premium) VALUES (?, ?, ?, ?, ?)",
        (code, poster_file_id, info, seasons_count, 1 if is_premium else 0)
    )
    conn.commit()
    conn.close()


def get_series(code: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT code, poster_file_id, info, seasons_count, is_premium FROM series WHERE code = ?", (code,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"code": row[0], "poster_file_id": row[1], "info": row[2], "seasons_count": row[3],
                "is_premium": bool(row[4])}
    return None


def delete_series(code: str) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM episodes WHERE series_code = ?", (code,))
    cur.execute("DELETE FROM series WHERE code = ?", (code,))
    deleted = cur.rowcount > 0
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
def get_premium_expiry(user_id: int):
    """Premium tugash vaqti (unix soniya) yoki None. Muddati o'tgan bo'lsa ham qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT expires_at FROM premium_users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None


def is_premium_active(user_id: int) -> bool:
    expiry = get_premium_expiry(user_id)
    return expiry is not None and expiry > int(time.time())


def grant_premium(user_id: int, days: int) -> int:
    """Premiumni `days` kunga uzaytiradi (amaldagi muddatga qo'shiladi). Yangi tugash vaqtini qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = int(time.time())
    cur.execute("SELECT expires_at FROM premium_users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    base = max(now, row[0]) if row else now
    new_expiry = base + days * 86400
    cur.execute(
        "INSERT OR REPLACE INTO premium_users (user_id, expires_at) VALUES (?, ?)",
        (user_id, new_expiry)
    )
    conn.commit()
    conn.close()
    return new_expiry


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


def process_premium_payment(user_id: int, charge_id: str, amount: int, days: int):
    """To'lovni qayd qilib, premiumni BITTA tranzaksiyada uzaytiradi.
    Yangi tugash vaqtini qaytaradi; bu to'lov avval qayd qilingan bo'lsa None (ikki marta berilmaydi)."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = int(time.time())
    try:
        cur.execute(
            "INSERT INTO payments (charge_id, user_id, amount, days, created_at) VALUES (?, ?, ?, ?, ?)",
            (charge_id, user_id, amount, days, now)
        )
    except sqlite3.IntegrityError:
        conn.close()
        return None
    cur.execute("SELECT expires_at FROM premium_users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    base = max(now, row[0]) if row else now
    new_expiry = base + days * 86400
    cur.execute(
        "INSERT OR REPLACE INTO premium_users (user_id, expires_at) VALUES (?, ?)",
        (user_id, new_expiry)
    )
    conn.commit()
    conn.close()
    return new_expiry


def get_payments_summary():
    """(to'lovlar soni, jami Stars) qaytaradi"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM payments")
    count, total = cur.fetchone()
    conn.close()
    return count, total


def set_content_premium(kind: str, code: str, flag: bool) -> bool:
    """Kino ('movie') yoki serialni ('series') premium/oddiy qiladi."""
    table = {"movie": "movies", "series": "series"}.get(kind)
    if table is None:
        raise ValueError("kind 'movie' yoki 'series' bo'lishi kerak")
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(f"UPDATE {table} SET is_premium = ? WHERE code = ?", (1 if flag else 0, code))
    changed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return changed


# ============ FOYDALANUVCHILAR ============
def add_user(user_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
    conn.commit()
    conn.close()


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
def get_ad():
    """{'url', 'version', 'updated_at'} yoki None (reklama o'chiq bo'lsa)"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT url, version, updated_at FROM ad_gate WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    if not row or not row[0]:
        return None
    return {"url": row[0], "version": row[1], "updated_at": row[2]}


def set_ad(url: str) -> int:
    """Yangi reklama o'rnatadi (versiya +1). url bo'sh bo'lsa reklama o'chadi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT version FROM ad_gate WHERE id = 1")
    row = cur.fetchone()
    version = (row[0] if row else 0) + 1
    cur.execute(
        "INSERT OR REPLACE INTO ad_gate (id, url, version, updated_at) VALUES (1, ?, ?, ?)",
        (url, version, int(time.time()))
    )
    cur.execute("DELETE FROM ad_passed WHERE version < ?", (version,))
    conn.commit()
    conn.close()
    return version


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
