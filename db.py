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

    # Eski bazada "movies" jadvali poster_file_id ustunisiz yaratilgan bo'lishi mumkin -
    # shuning uchun mavjud ustunlarni tekshirib, yetishmasa qo'shib qo'yamiz (migratsiya)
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
        CREATE TABLE IF NOT EXISTS premium_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            photo_file_id TEXT NOT NULL,
            user_label TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at INTEGER NOT NULL,
            decided_at INTEGER,
            decided_by INTEGER
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS request_messages (
            request_id INTEGER NOT NULL,
            admin_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL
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
    """Mavsumdagi barcha qismlarni o'chiradi (boshqa mavsumlarga tegmaydi). O'chirilgan sonni qaytaradi."""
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


def _extend_premium(cur, user_id: int, days: int, now: int) -> int:
    """Premium muddatini uzaytiradi (amaldagi muddatga qo'shiladi). Yangi tugash vaqtini qaytaradi."""
    cur.execute("SELECT expires_at FROM premium_users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    base = max(now, row[0]) if row else now
    new_expiry = base + days * 86400
    cur.execute(
        "INSERT OR REPLACE INTO premium_users (user_id, expires_at) VALUES (?, ?)",
        (user_id, new_expiry)
    )
    return new_expiry


def grant_premium(user_id: int, days: int) -> int:
    """Premiumni `days` kunga uzaytiradi. Yangi tugash vaqtini qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    new_expiry = _extend_premium(cur, user_id, days, int(time.time()))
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


# ---------- To'lov cheklari (karta orqali) ----------
def create_request(user_id: int, photo_file_id: str, user_label: str):
    """Yangi chek so'rovini yaratadi. Foydalanuvchining kutilayotgan so'rovi bor bo'lsa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM premium_requests WHERE user_id = ? AND status = 'pending'", (user_id,))
    if cur.fetchone():
        conn.close()
        return None
    cur.execute(
        "INSERT INTO premium_requests (user_id, photo_file_id, user_label, status, created_at) "
        "VALUES (?, ?, ?, 'pending', ?)",
        (user_id, photo_file_id, user_label, int(time.time()))
    )
    request_id = cur.lastrowid
    conn.commit()
    conn.close()
    return request_id


def has_pending_request(user_id: int) -> bool:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM premium_requests WHERE user_id = ? AND status = 'pending'", (user_id,))
    found = cur.fetchone() is not None
    conn.close()
    return found


def _row_to_request(row):
    return {"id": row[0], "user_id": row[1], "photo_file_id": row[2], "user_label": row[3], "status": row[4]}


def get_request(request_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT id, user_id, photo_file_id, user_label, status FROM premium_requests WHERE id = ?",
        (request_id,)
    )
    row = cur.fetchone()
    conn.close()
    return _row_to_request(row) if row else None


def get_pending_requests(limit: int = 10):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT id, user_id, photo_file_id, user_label, status FROM premium_requests "
        "WHERE status = 'pending' ORDER BY id LIMIT ?",
        (limit,)
    )
    rows = cur.fetchall()
    conn.close()
    return [_row_to_request(r) for r in rows]


def delete_request(request_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM request_messages WHERE request_id = ?", (request_id,))
    cur.execute("DELETE FROM premium_requests WHERE id = ?", (request_id,))
    conn.commit()
    conn.close()


def add_request_message(request_id: int, admin_id: int, message_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO request_messages (request_id, admin_id, message_id) VALUES (?, ?, ?)",
        (request_id, admin_id, message_id)
    )
    conn.commit()
    conn.close()


def get_request_messages(request_id: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT admin_id, message_id FROM request_messages WHERE request_id = ?", (request_id,))
    rows = cur.fetchall()
    conn.close()
    return rows


def approve_request(request_id: int, admin_id: int, days: int):
    """So'rovni tasdiqlab, premiumni BITTA tranzaksiyada beradi.
    (user_id, yangi_tugash_vaqti) qaytaradi; so'rov allaqachon hal qilingan bo'lsa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = int(time.time())
    cur.execute(
        "UPDATE premium_requests SET status = 'approved', decided_at = ?, decided_by = ? "
        "WHERE id = ? AND status = 'pending'",
        (now, admin_id, request_id)
    )
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute("SELECT user_id FROM premium_requests WHERE id = ?", (request_id,))
    user_id = cur.fetchone()[0]
    new_expiry = _extend_premium(cur, user_id, days, now)
    conn.commit()
    conn.close()
    return user_id, new_expiry


def reject_request(request_id: int, admin_id: int):
    """So'rovni rad etadi. user_id qaytaradi; so'rov allaqachon hal qilingan bo'lsa None."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "UPDATE premium_requests SET status = 'rejected', decided_at = ?, decided_by = ? "
        "WHERE id = ? AND status = 'pending'",
        (int(time.time()), admin_id, request_id)
    )
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute("SELECT user_id FROM premium_requests WHERE id = ?", (request_id,))
    user_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return user_id


def count_requests_by_status() -> dict:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT status, COUNT(*) FROM premium_requests GROUP BY status")
    counts = {"pending": 0, "approved": 0, "rejected": 0}
    counts.update({status: n for status, n in cur.fetchall()})
    conn.close()
    return counts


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
