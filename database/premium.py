"""Premium ekotizimi bazasi: promokodlar, do'stga sovg'a va Telegram Stars to'lovlari."""

import re
import time
from typing import Callable


def init_premium_tables(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS promo_codes (
            code TEXT PRIMARY KEY,
            days INTEGER NOT NULL DEFAULT 0,
            tokens INTEGER NOT NULL DEFAULT 0,
            max_uses INTEGER NOT NULL DEFAULT 1,
            used_count INTEGER NOT NULL DEFAULT 0,
            expires_at INTEGER,
            created_at INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS promo_redemptions (
            code TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            redeemed_at INTEGER NOT NULL,
            PRIMARY KEY (code, user_id)
        )
    """)


def normalize_promo_code(raw: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]", "", (raw or "").strip().upper())
    return clean[:32]


def create_promo_code(connect: Callable, code: str, days: int = 0, tokens: int = 0,
                      max_uses: int = 1, expires_at: int | None = None) -> str | None:
    clean = normalize_promo_code(code)
    if not clean or (days <= 0 and tokens <= 0) or max_uses <= 0:
        return None
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO promo_codes (code, days, tokens, max_uses, used_count, expires_at, created_at) "
        "VALUES (?, ?, ?, ?, 0, ?, ?)",
        (clean, max(0, int(days)), max(0, int(tokens)), int(max_uses), expires_at, int(time.time())),
    )
    conn.commit()
    conn.close()
    return clean


def list_promo_codes(connect: Callable, limit: int = 20) -> list[dict]:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT code, days, tokens, max_uses, used_count, expires_at, created_at "
        "FROM promo_codes ORDER BY created_at DESC LIMIT ?",
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "code": r[0],
            "days": r[1],
            "tokens": r[2],
            "max_uses": r[3],
            "used_count": r[4],
            "expires_at": r[5],
            "created_at": r[6],
        }
        for r in rows
    ]


def delete_promo_code(connect: Callable, code: str) -> bool:
    clean = normalize_promo_code(code)
    if not clean:
        return False
    conn = connect()
    cur = conn.cursor()
    cur.execute("DELETE FROM promo_codes WHERE code = ?", (clean,))
    removed = cur.rowcount > 0
    conn.commit()
    conn.close()
    return removed


def redeem_promo_code(connect: Callable, add_tokens_tx: Callable, apply_premium_fn: Callable,
                      user_id: int, code: str) -> dict:
    clean = normalize_promo_code(code)
    if not clean:
        return {"ok": False, "reason": "not_found"}
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT days, tokens, max_uses, used_count, expires_at FROM promo_codes WHERE code = ?",
        (clean,),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return {"ok": False, "reason": "not_found"}
    days, tokens, max_uses, used_count, expires_at = row
    if expires_at is not None and expires_at <= now:
        conn.close()
        return {"ok": False, "reason": "expired"}
    if used_count >= max_uses:
        conn.close()
        return {"ok": False, "reason": "exhausted"}

    cur.execute("SELECT 1 FROM promo_redemptions WHERE code = ? AND user_id = ?", (clean, user_id))
    if cur.fetchone():
        conn.close()
        return {"ok": False, "reason": "already_used"}

    cur.execute(
        "UPDATE promo_codes SET used_count = used_count + 1 WHERE code = ? AND used_count < max_uses",
        (clean,),
    )
    if cur.rowcount == 0:
        conn.close()
        return {"ok": False, "reason": "exhausted"}

    cur.execute(
        "INSERT INTO promo_redemptions (code, user_id, redeemed_at) VALUES (?, ?, ?)",
        (clean, user_id, now),
    )

    expires_premium = None
    if days > 0:
        expires_premium, _ = apply_premium_fn(cur, user_id, days, 1, now)
    balance = None
    if tokens > 0:
        balance = add_tokens_tx(cur, user_id, tokens, f"promo_{clean}", now)

    conn.commit()
    conn.close()
    return {
        "ok": True,
        "code": clean,
        "days": days,
        "tokens": tokens,
        "expires_at": expires_premium,
        "balance": balance,
    }


def gift_tokens_as_premium(connect: Callable, apply_premium_fn: Callable,
                           sender_id: int, recipient_id: int, cost: int, days: int) -> dict:
    if sender_id == recipient_id:
        return {"ok": False, "reason": "self"}
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "UPDATE wallets SET tokens = tokens - ? WHERE user_id = ? AND tokens >= ?",
        (cost, sender_id, cost),
    )
    if cur.rowcount == 0:
        conn.close()
        return {"ok": False, "reason": "insufficient"}

    cur.execute(
        "INSERT INTO token_log (user_id, delta, reason, created_at) VALUES (?, ?, ?, ?)",
        (sender_id, -cost, f"gift_prem_{recipient_id}_{days}d", now),
    )
    expiry, new_tier = apply_premium_fn(cur, recipient_id, days, 1, now)
    cur.execute("SELECT tokens FROM wallets WHERE user_id = ?", (sender_id,))
    balance = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return {
        "ok": True,
        "recipient_id": recipient_id,
        "days": days,
        "expires_at": expiry,
        "tier": new_tier,
        "balance": balance,
    }


def record_stars_payment(connect: Callable, apply_premium_fn: Callable,
                         charge_id: str, user_id: int, stars_amount: int, days: int) -> dict | None:
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO payments (charge_id, user_id, amount, days, created_at) VALUES (?, ?, ?, ?, ?)",
        (charge_id, user_id, int(stars_amount), int(days), now),
    )
    if cur.rowcount == 0:
        conn.close()
        return None
    expiry, new_tier = apply_premium_fn(cur, user_id, int(days), 1, now)
    conn.commit()
    conn.close()
    return {"user_id": user_id, "expires_at": expiry, "tier": new_tier, "days": int(days), "stars": int(stars_amount)}
