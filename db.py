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
    # Premium darajalari (migratsiya)
    cur.execute("PRAGMA table_info(premium_users)")
    if "tier" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE premium_users ADD COLUMN tier INTEGER NOT NULL DEFAULT 1")
    cur.execute("PRAGMA table_info(payment_requests)")
    if "tier" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE payment_requests ADD COLUMN tier INTEGER NOT NULL DEFAULT 1")
    for table in ("movies", "series"):
        cur.execute(f"PRAGMA table_info({table})")
        if "premium_level" not in [row[1] for row in cur.fetchall()]:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN premium_level INTEGER NOT NULL DEFAULT 0")
            # eski premium kontent -> 1-daraja (Standart): barcha pullik tariflar ko'ra oladi
            cur.execute(f"UPDATE {table} SET premium_level = 1 WHERE is_premium = 1")
    cur.execute("PRAGMA table_info(movies)")
    if "hd_video_file_id" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE movies ADD COLUMN hd_video_file_id TEXT")
    # kontent turi endi ikkita: oddiy (0) va premium (1)
    for table in ("movies", "series"):
        cur.execute(f"UPDATE {table} SET premium_level = 1 WHERE premium_level > 1")
    cur.execute("PRAGMA table_info(ad_gate)")
    if "enabled" not in [row[1] for row in cur.fetchall()]:
        cur.execute("ALTER TABLE ad_gate ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
    conn.commit()
    conn.close()


# ============ FILMLAR ============
def add_movie(code: str, poster_file_id: str, video_file_id: str, info: str, premium_level: int = 0,
              hd_video_file_id: str = None):
    """premium_level: 0 - oddiy, 1 - premium. hd_video_file_id - 1080p versiya (ixtiyoriy)"""
    level = 1 if int(premium_level) > 0 else 0
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO movies (code, poster_file_id, video_file_id, info, is_premium, premium_level, "
        "hd_video_file_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (code, poster_file_id, video_file_id, info, level, level, hd_video_file_id)
    )
    conn.commit()
    conn.close()


def get_movie(code: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "SELECT code, poster_file_id, video_file_id, info, premium_level, hd_video_file_id FROM movies WHERE code = ?",
        (code,)
    )
    row = cur.fetchone()
    conn.close()
    if row:
        return {"code": row[0], "poster_file_id": row[1], "video_file_id": row[2], "info": row[3],
                "premium_level": row[4], "is_premium": row[4] > 0, "hd_video_file_id": row[5]}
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
def add_series(code: str, poster_file_id: str, info: str, seasons_count: int, premium_level: int = 0):
    """premium_level: 0 - oddiy, 1 - premium"""
    level = 1 if int(premium_level) > 0 else 0
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO series (code, poster_file_id, info, seasons_count, is_premium, premium_level) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (code, poster_file_id, info, seasons_count, 1 if level > 0 else 0, level)
    )
    conn.commit()
    conn.close()


def get_series(code: str):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute("SELECT code, poster_file_id, info, seasons_count, premium_level FROM series WHERE code = ?", (code,))
    row = cur.fetchone()
    conn.close()
    if row:
        return {"code": row[0], "poster_file_id": row[1], "info": row[2], "seasons_count": row[3],
                "premium_level": row[4], "is_premium": row[4] > 0}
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
        "INSERT OR REPLACE INTO premium_users (user_id, expires_at, tier) VALUES (?, ?, ?)",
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
    """Kino ('movie') yoki serialning ('series') darajasini o'rnatadi: 0 - oddiy, 1 - Standart, 2 - VIP, 3 - Ultra."""
    table = {"movie": "movies", "series": "series"}.get(kind)
    if table is None:
        raise ValueError("kind 'movie' yoki 'series' bo'lishi kerak")
    level = 1 if int(level) > 0 else 0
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
def create_payment_request(user_id: int, file_id: str, tier: int = 1) -> int:
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO payment_requests (user_id, file_id, status, created_at, tier) VALUES (?, ?, 'pending', ?, ?)",
        (user_id, file_id, int(time.time()), tier)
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


def approve_payment_request(req_id: int, days: int):
    """Chekni tasdiqlab, chekdagi tarifni BITTA tranzaksiyada beradi.
    {'user_id', 'expires_at', 'tier'} qaytaradi; chek topilmasa yoki allaqachon ko'rib chiqilgan bo'lsa None."""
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
    cur.execute("SELECT user_id, tier FROM payment_requests WHERE id = ?", (req_id,))
    user_id, tier = cur.fetchone()
    new_expiry, new_tier = _apply_premium(cur, user_id, days, tier, now)
    conn.commit()
    conn.close()
    return {"user_id": user_id, "expires_at": new_expiry, "tier": new_tier}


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
