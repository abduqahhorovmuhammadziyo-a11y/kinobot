import sqlite3
import os

# Railway'da Volume ulangan bo'lsa, /data papkasida doimiy saqlanadi.
# Agar DB_PATH o'zgaruvchisi berilmagan bo'lsa (mahalliy kompyuterda), oddiy joyda saqlanadi.
DB_NAME = os.getenv("DB_PATH", "uzfilm.db")


def init_db():
    """Bazani va jadvalni yaratadi (agar mavjud bo'lmasa)"""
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
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            joined_date TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def add_movie(code: str, video_file_id: str, info: str):
    """Yangi filmni bazaga qo'shadi. Agar kod band bo'lsa, ustiga yozadi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO movies (code, video_file_id, info) VALUES (?, ?, ?)",
        (code, video_file_id, info)
    )
    conn.commit()
    conn.close()


def get_movie(code: str):
    """Kod orqali filmni topadi. Topilmasa None qaytaradi."""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT code, video_file_id, info FROM movies WHERE code = ?", (code,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"code": row[0], "video_file_id": row[1], "info": row[2]}
    return None


def delete_movie(code: str) -> bool:
    """Kod orqali filmni o'chiradi. Muvaffaqiyatli bo'lsa True qaytaradi."""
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


def add_user(user_id: int):
    """Foydalanuvchini bazaga qo'shadi (agar mavjud bo'lmasa)"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
    conn.commit()
    conn.close()


def get_all_users():
    """Barcha foydalanuvchilar ID ro'yxatini qaytaradi"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users")
    rows = cur.fetchall()
    conn.close()
    return [row[0] for row in rows]


def count_users() -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM users")
    count = cur.fetchone()[0]
    conn.close()
    return count
