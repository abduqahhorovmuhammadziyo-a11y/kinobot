import sqlite3
import os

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

    conn.commit()
    conn.close()


# ============ FILMLAR ============
def add_movie(code: str, poster_file_id: str, video_file_id: str, info: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO movies (code, poster_file_id, video_file_id, info) VALUES (?, ?, ?, ?)",
        (code, poster_file_id, video_file_id, info)
    )
    conn.commit()
    conn.close()


def get_movie(code: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT code, poster_file_id, video_file_id, info FROM movies WHERE code = ?", (code,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"code": row[0], "poster_file_id": row[1], "video_file_id": row[2], "info": row[3]}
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
def add_series(code: str, poster_file_id: str, info: str, seasons_count: int):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO series (code, poster_file_id, info, seasons_count) VALUES (?, ?, ?, ?)",
        (code, poster_file_id, info, seasons_count)
    )
    conn.commit()
    conn.close()


def get_series(code: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT code, poster_file_id, info, seasons_count FROM series WHERE code = ?", (code,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"code": row[0], "poster_file_id": row[1], "info": row[2], "seasons_count": row[3]}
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
