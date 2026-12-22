"""O'yinlar markazi bazasi: XP/unvonlar, kunlik energiya, Emoji topishmoq, Sirli Quti, 1v1 Duel va Guruh o'yini."""

import json
import random
import secrets
import time
from datetime import datetime, timezone, timedelta
from typing import Callable

UZ_TZ = timezone(timedelta(hours=5))

RANKS = [
    (0, "🍿", "Yangi tomoshabin"),
    (50, "🎬", "Kinoman"),
    (200, "🎭", "Kinosinachi"),
    (500, "🎥", "Rejissyor"),
    (1000, "🏆", "Oskar Egasi"),
]

STARTER_EMOJIS = [
    {
        "emojis": "🚢 🧊 💔 🎶",
        "options": ["Titanik", "Po'lat kemalar", "Karib dengizi qaroqchilari", "Hayot-mamot"],
        "correct_index": 0,
    },
    {
        "emojis": "🕷️ 🧑 🕸️ 🏙️",
        "options": ["Betmen", "O'rgimchak odam", "Temir odam", "Dedpul"],
        "correct_index": 1,
    },
    {
        "emojis": "🦁 👑 🌅 🐗",
        "options": ["Madagaskar", "Maugli", "Qirol sher", "Zootopia"],
        "correct_index": 2,
    },
    {
        "emojis": "🕶️ 💊 🟢 💻",
        "options": ["Matritsa", "Muqaddima", "Tron", "Qora ko'zgu"],
        "correct_index": 0,
    },
    {
        "emojis": "⚡ 👓 🪄 🏰",
        "options": ["Uzuklar hukmdori", "Garri Potter", "Narniya", "Doktor Strenj"],
        "correct_index": 1,
    },
    {
        "emojis": "🏠 😱 🎄 🪤",
        "options": ["Grinch", "Elf", "Uyda yolg'iz", "Qorbobo"],
        "correct_index": 2,
    },
    {
        "emojis": "🏎️ 🔥 💨 👨‍👩‍👧‍👦",
        "options": ["Need for Speed", "Taksi", "Forsaj", "Ford Ferrariga qarshi"],
        "correct_index": 2,
    },
    {
        "emojis": "🚀 🕳️ ⏳ 👨‍👧",
        "options": ["Gravitatsiya", "Interstellar", "Marslik", "Yulduzlar jangi"],
        "correct_index": 1,
    },
    {
        "emojis": "💙 🌿 🌳 🛸",
        "options": ["Avatar", "Dyuna", "Galaktika qo'riqchilari", "Alita"],
        "correct_index": 0,
    },
    {
        "emojis": "🦇 🃏 🌃 💣",
        "options": ["Joker", "Qora ritsar", "O'z joniga qasdchilar", "Venom"],
        "correct_index": 1,
    },
    {
        "emojis": "🔨 🌧️ ⛓️ 🕊️",
        "options": ["Yashil milya", "Qochish rejasi", "Shoushenkdan qochish", "Alkatras"],
        "correct_index": 2,
    },
    {
        "emojis": "👦 🎭 💰 🇺🇿",
        "options": ["Mahallada duv-duv gap", "Shum bola", "Suyunchi", "Kelinlar qo'zg'oloni"],
        "correct_index": 1,
    },
]


def _today_str(ts: int | None = None) -> str:
    return datetime.fromtimestamp(ts or int(time.time()), UZ_TZ).strftime("%Y-%m-%d")


def get_rank_info(xp: int) -> dict:
    xp = max(0, int(xp or 0))
    cur_idx = 0
    for idx, (threshold, _, _) in enumerate(RANKS):
        if xp >= threshold:
            cur_idx = idx
    _, emoji, title = RANKS[cur_idx]
    next_xp = RANKS[cur_idx + 1][0] if cur_idx + 1 < len(RANKS) else None
    return {
        "level": cur_idx + 1,
        "emoji": emoji,
        "title": title,
        "xp": xp,
        "next_xp": next_xp,
    }


def seed_starter_emojis(cur):
    cur.execute("SELECT COUNT(*) FROM emoji_puzzles")
    if cur.fetchone()[0] > 0:
        return
    now = int(time.time())
    for item in STARTER_EMOJIS:
        cur.execute(
            "INSERT INTO emoji_puzzles (emojis, options_json, correct_index, movie_code, active, created_at) "
            "VALUES (?, ?, ?, NULL, 1, ?)",
            (item["emojis"], json.dumps(item["options"], ensure_ascii=False), item["correct_index"], now),
        )


def init_games_tables(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_xp (
            user_id INTEGER PRIMARY KEY,
            xp INTEGER NOT NULL DEFAULT 0,
            wins INTEGER NOT NULL DEFAULT 0,
            duels_played INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_limits (
            user_id INTEGER NOT NULL,
            day TEXT NOT NULL,
            kind TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, day, kind)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS emoji_puzzles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            emojis TEXT NOT NULL,
            options_json TEXT NOT NULL,
            correct_index INTEGER NOT NULL,
            movie_code TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS emoji_attempts (
            user_id INTEGER NOT NULL,
            puzzle_id INTEGER NOT NULL,
            is_correct INTEGER NOT NULL,
            answered_at INTEGER NOT NULL,
            PRIMARY KEY (user_id, puzzle_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS duels (
            code TEXT PRIMARY KEY,
            creator_id INTEGER NOT NULL,
            opponent_id INTEGER,
            question_ids_json TEXT NOT NULL,
            creator_score INTEGER NOT NULL DEFAULT 0,
            opponent_score INTEGER NOT NULL DEFAULT 0,
            creator_idx INTEGER NOT NULL DEFAULT 0,
            opponent_idx INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'open',
            winner_id INTEGER,
            created_at INTEGER NOT NULL,
            finished_at INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS group_games (
            chat_id INTEGER PRIMARY KEY,
            question_id INTEGER NOT NULL,
            answered_by INTEGER,
            active INTEGER NOT NULL DEFAULT 1,
            updated_at INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS group_scores (
            chat_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            full_name TEXT NOT NULL DEFAULT '',
            score INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (chat_id, user_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS kino_battles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title_a TEXT NOT NULL,
            code_a TEXT,
            title_b TEXT NOT NULL,
            code_b TEXT,
            votes_a INTEGER NOT NULL DEFAULT 0,
            votes_b INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            created_at INTEGER NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS battle_votes (
            battle_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            choice TEXT NOT NULL,
            voted_at INTEGER NOT NULL,
            PRIMARY KEY (battle_id, user_id)
        )
    """)
    seed_starter_emojis(cur)
    seed_starter_battles(cur)


def _add_xp_tx(cur, user_id: int, amount: int, win_delta: int = 0, duel_delta: int = 0, now: int | None = None):
    now = now or int(time.time())
    cur.execute(
        "INSERT INTO user_xp (user_id, xp, wins, duels_played, updated_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET "
        "xp = MAX(0, user_xp.xp + excluded.xp), "
        "wins = user_xp.wins + excluded.wins, "
        "duels_played = user_xp.duels_played + excluded.duels_played, "
        "updated_at = excluded.updated_at",
        (user_id, max(0, amount), win_delta, duel_delta, now),
    )


def add_xp(connect: Callable, user_id: int, amount: int, win_delta: int = 0, duel_delta: int = 0) -> dict:
    conn = connect()
    cur = conn.cursor()
    _add_xp_tx(cur, user_id, amount, win_delta=win_delta, duel_delta=duel_delta)
    cur.execute("SELECT xp, wins, duels_played FROM user_xp WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.commit()
    conn.close()
    rank = get_rank_info(row[0] if row else 0)
    rank["wins"] = row[1] if row else 0
    rank["duels_played"] = row[2] if row else 0
    return rank


def get_user_game_profile(connect: Callable, user_id: int) -> dict:
    today = _today_str()
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT xp, wins, duels_played FROM user_xp WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    cur.execute(
        "SELECT kind, used FROM daily_limits WHERE user_id = ? AND day = ?",
        (user_id, today),
    )
    limits = dict(cur.fetchall())
    conn.close()
    xp, wins, duels_played = row if row else (0, 0, 0)
    info = get_rank_info(xp)
    info["wins"] = wins
    info["duels_played"] = duels_played
    info["quiz_used_today"] = limits.get("quiz", 0)
    info["box_used_today"] = limits.get("box", 0)
    info["game_tokens_today"] = limits.get("game_tok", 0)
    info["quiz_tokens_today"] = limits.get("quiz_tok", 0)
    return info


def get_daily_usage(connect: Callable, user_id: int, kind: str) -> int:
    today = _today_str()
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT used FROM daily_limits WHERE user_id = ? AND day = ? AND kind = ?",
        (user_id, today, kind),
    )
    row = cur.fetchone()
    conn.close()
    return row[0] if row else 0


def consume_daily_limit(connect: Callable, user_id: int, kind: str, limit: int) -> tuple[bool, int]:
    """Kunlik limitni tekshiradi va 1 taga oshiradi. (ruxsat_bor, yangi_ishlatilgan) qaytaradi."""
    today = _today_str()
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO daily_limits (user_id, day, kind, used) VALUES (?, ?, ?, 0)",
        (user_id, today, kind),
    )
    cur.execute(
        "UPDATE daily_limits SET used = used + 1 "
        "WHERE user_id = ? AND day = ? AND kind = ? AND used < ?",
        (user_id, today, kind, limit),
    )
    allowed = cur.rowcount > 0
    cur.execute(
        "SELECT used FROM daily_limits WHERE user_id = ? AND day = ? AND kind = ?",
        (user_id, today, kind),
    )
    used = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return allowed, used


def consume_daily_allowance(connect: Callable, user_id: int, kind: str,
                            amount: int, limit: int) -> int:
    """Kunlik limit doirasida ko'pi bilan `amount` birlik ajratadi va haqiqatda berilgan miqdorni qaytaradi."""
    if amount <= 0 or limit <= 0:
        return 0
    today = _today_str()
    conn = connect()
    cur = conn.cursor()
    cur.execute("BEGIN IMMEDIATE")
    cur.execute(
        "INSERT OR IGNORE INTO daily_limits (user_id, day, kind, used) VALUES (?, ?, ?, 0)",
        (user_id, today, kind),
    )
    cur.execute(
        "SELECT used FROM daily_limits WHERE user_id = ? AND day = ? AND kind = ?",
        (user_id, today, kind),
    )
    used = cur.fetchone()[0]
    grant = max(0, min(int(amount), int(limit) - int(used)))
    if grant > 0:
        cur.execute(
            "UPDATE daily_limits SET used = used + ? WHERE user_id = ? AND day = ? AND kind = ?",
            (grant, user_id, today, kind),
        )
    conn.commit()
    conn.close()
    return grant


def grant_capped_game_tokens(connect: Callable, add_tokens_fn: Callable, user_id: int,
                             amount: int, reason: str, daily_token_cap: int | None = None,
                             source_kind: str | None = None,
                             source_limit: int | None = None) -> int:
    """O'yin token mukofotini kunlik umumiy va manba limitlari doirasida atomik beradi."""
    grant = int(amount)
    if grant <= 0:
        return 0
    if source_kind and source_limit is not None:
        grant = consume_daily_allowance(connect, user_id, source_kind, grant, source_limit)
    if grant > 0 and daily_token_cap is not None:
        grant = consume_daily_allowance(connect, user_id, "game_tok", grant, daily_token_cap)
    if grant > 0:
        add_tokens_fn(user_id, grant, reason)
    return grant


def get_group_cooldown_left(connect: Callable, chat_id: int, cooldown_seconds: int) -> int:
    """Guruhda keyingi savolgacha qolgan kutish soniyasini qaytaradi (0 = tayyor)."""
    if cooldown_seconds <= 0:
        return 0
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT updated_at FROM group_games WHERE chat_id = ?", (chat_id,))
    row = cur.fetchone()
    conn.close()
    if not row or not row[0]:
        return 0
    left = int(cooldown_seconds) - (now - int(row[0]))
    return max(0, left)


# ============ EMOJI TOPISHMOQ ============
def add_emoji_puzzle(connect: Callable, emojis: str, options: list[str],
                     correct_index: int, movie_code: str | None = None) -> int:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO emoji_puzzles (emojis, options_json, correct_index, movie_code, active, created_at) "
        "VALUES (?, ?, ?, ?, 1, ?)",
        (emojis, json.dumps(options, ensure_ascii=False), int(correct_index), movie_code, int(time.time())),
    )
    pid = cur.lastrowid
    conn.commit()
    conn.close()
    return pid


def get_next_emoji_puzzle(connect: Callable, user_id: int) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT p.id, p.emojis, p.options_json, p.correct_index, p.movie_code "
        "FROM emoji_puzzles p "
        "WHERE p.active = 1 AND p.id NOT IN ("
        "  SELECT puzzle_id FROM emoji_attempts WHERE user_id = ?"
        ") ORDER BY p.id ASC LIMIT 1",
        (user_id,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "id": row[0],
        "emojis": row[1],
        "options": json.loads(row[2]),
        "correct_index": row[3],
        "movie_code": row[4],
    }


def submit_emoji_answer(connect: Callable, add_tokens_fn: Callable, user_id: int,
                        puzzle_id: int, selected_index: int,
                        reward_tokens: int = 1, xp_reward: int = 15,
                        daily_source_limit: int | None = None,
                        daily_token_cap: int | None = None) -> dict | None:
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute("BEGIN IMMEDIATE")
    cur.execute(
        "SELECT options_json, correct_index, movie_code FROM emoji_puzzles WHERE id = ?",
        (puzzle_id,),
    )
    prow = cur.fetchone()
    if not prow:
        conn.close()
        return None
    options = json.loads(prow[0])
    correct_index = int(prow[1])
    movie_code = prow[2]
    is_correct = 1 if int(selected_index) == correct_index else 0

    cur.execute(
        "INSERT OR IGNORE INTO emoji_attempts (user_id, puzzle_id, is_correct, answered_at) VALUES (?, ?, ?, ?)",
        (user_id, puzzle_id, is_correct, now),
    )
    if cur.rowcount == 0:
        conn.rollback()
        conn.close()
        return None
    xp_earned = xp_reward if is_correct else 3
    _add_xp_tx(cur, user_id, xp_earned, win_delta=is_correct, now=now)
    conn.commit()
    conn.close()

    tokens_earned = 0
    cap_reached = False
    if is_correct and reward_tokens > 0:
        tokens_earned = grant_capped_game_tokens(
            connect, add_tokens_fn, user_id, reward_tokens, "emoji_correct",
            daily_token_cap=daily_token_cap,
            source_kind="quiz_tok" if daily_source_limit is not None else None,
            source_limit=daily_source_limit,
        )
        cap_reached = tokens_earned < reward_tokens

    return {
        "is_correct": bool(is_correct),
        "correct_answer": options[correct_index] if 0 <= correct_index < len(options) else "",
        "movie_code": movie_code,
        "tokens_earned": tokens_earned,
        "token_cap_reached": cap_reached,
        "xp_earned": xp_earned,
    }


# ============ SIRLI KINO QUTISI (LUCKY BOX) ============
def open_lucky_box(connect: Callable, add_tokens_fn: Callable, grant_premium_fn: Callable,
                   user_id: int, premium_tier: int, box_limit: int,
                   xp_reward: int = 10, rng: random.Random | None = None,
                   daily_token_cap: int | None = None) -> dict | None:
    """Kunlik limit doirasida Sirli Qutini ochadi. Limit tugagan bo'lsa None."""
    allowed, used = consume_daily_limit(connect, user_id, "box", box_limit)
    if not allowed:
        return None

    r = rng or random
    roll = r.random()
    prize_type = "tokens"
    tokens_won = 0
    xp_won = xp_reward
    vip_days_won = 0

    if premium_tier == 0 and roll < 0.14:
        prize_type = "vip_trial"
        vip_days_won = 1
        grant_premium_fn(user_id, 1, 1)
        xp_won += 20
        label = "🎁 1 kunlik Premium!"
    elif roll < 0.30:
        raw_tokens = 5 if premium_tier > 0 else 3
        tokens_won = grant_capped_game_tokens(
            connect, add_tokens_fn, user_id, raw_tokens, "lucky_box_jackpot",
            daily_token_cap=daily_token_cap,
        )
        if tokens_won > 0:
            prize_type = "jackpot_tokens"
            xp_won += 15
            label = f"💰 Jackpot! +{tokens_won} token"
        else:
            prize_type = "xp"
            xp_won = 35
            label = f"⚡ +{xp_won} XP (kunlik token limiti to'lgan)"
    elif roll < 0.72:
        raw_tokens = 2 if premium_tier > 0 else 1
        tokens_won = grant_capped_game_tokens(
            connect, add_tokens_fn, user_id, raw_tokens, "lucky_box",
            daily_token_cap=daily_token_cap,
        )
        if tokens_won > 0:
            prize_type = "tokens"
            label = f"🪙 +{tokens_won} token"
        else:
            prize_type = "xp"
            xp_won = 25
            label = f"⚡ +{xp_won} XP (kunlik token limiti to'lgan)"
    else:
        prize_type = "xp"
        xp_won = 35 if premium_tier > 0 else 25
        label = f"⚡ +{xp_won} XP (Kinoman tajribasi)"

    rank = add_xp(connect, user_id, xp_won)
    return {
        "prize_type": prize_type,
        "label": label,
        "tokens_won": tokens_won,
        "xp_won": xp_won,
        "vip_days_won": vip_days_won,
        "used": used,
        "limit": box_limit,
        "rank": rank,
    }


# ============ 1v1 KINO DUEL ============
def create_duel(connect: Callable, creator_id: int, count: int = 5) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT id FROM quiz_questions WHERE active = 1")
    all_ids = [r[0] for r in cur.fetchall()]
    if not all_ids:
        conn.close()
        return None
    picked = random.sample(all_ids, min(count, len(all_ids)))
    code = secrets.token_hex(3).upper()
    now = int(time.time())
    cur.execute(
        "INSERT INTO duels (code, creator_id, opponent_id, question_ids_json, status, created_at) "
        "VALUES (?, ?, NULL, ?, 'open', ?)",
        (code, creator_id, json.dumps(picked), now),
    )
    conn.commit()
    conn.close()
    return {"code": code, "creator_id": creator_id, "question_ids": picked, "status": "open"}


def get_duel(connect: Callable, code: str) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT code, creator_id, opponent_id, question_ids_json, "
        "creator_score, opponent_score, creator_idx, opponent_idx, status, winner_id "
        "FROM duels WHERE code = ?",
        (code.upper(),),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "code": row[0],
        "creator_id": row[1],
        "opponent_id": row[2],
        "question_ids": json.loads(row[3]),
        "creator_score": row[4],
        "opponent_score": row[5],
        "creator_idx": row[6],
        "opponent_idx": row[7],
        "status": row[8],
        "winner_id": row[9],
    }


def join_duel(connect: Callable, code: str, user_id: int) -> dict | None:
    code = code.upper()
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "UPDATE duels SET opponent_id = ?, status = 'active' "
        "WHERE code = ? AND creator_id != ? AND opponent_id IS NULL AND status = 'open'",
        (user_id, code, user_id),
    )
    conn.commit()
    conn.close()
    return get_duel(connect, code)


def get_duel_question(connect: Callable, duel: dict, user_id: int) -> dict | None:
    if user_id == duel["creator_id"]:
        idx = duel["creator_idx"]
    elif user_id == duel["opponent_id"]:
        idx = duel["opponent_idx"]
    else:
        return None
    qids = duel["question_ids"]
    if idx >= len(qids):
        return None
    qid = qids[idx]
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, question_text, photo_file_id, options_json, correct_index FROM quiz_questions WHERE id = ?",
        (qid,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "index": idx,
        "total": len(qids),
        "id": row[0],
        "question_text": row[1],
        "photo_file_id": row[2],
        "options": json.loads(row[3]),
        "correct_index": row[4],
    }


def submit_duel_answer(connect: Callable, add_tokens_fn: Callable, code: str,
                       user_id: int, selected_index: int,
                       win_tokens: int = 3, xp_win: int = 40,
                       draw_tokens: int = 1,
                       daily_source_limit: int | None = None,
                       daily_token_cap: int | None = None) -> dict | None:
    code = code.upper()
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT creator_id, opponent_id, question_ids_json, "
        "creator_score, opponent_score, creator_idx, opponent_idx, status, winner_id "
        "FROM duels WHERE code = ?",
        (code,),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    creator_id, opponent_id, qids_json, c_score, o_score, c_idx, o_idx, status, winner_id = row
    qids = json.loads(qids_json)
    total = len(qids)

    if user_id == creator_id:
        is_creator = True
        idx = c_idx
    elif user_id == opponent_id:
        is_creator = False
        idx = o_idx
    else:
        conn.close()
        return None

    if status == "finished" or idx >= total:
        conn.close()
        return None

    cur.execute("SELECT options_json, correct_index FROM quiz_questions WHERE id = ?", (qids[idx],))
    qrow = cur.fetchone()
    if not qrow:
        conn.close()
        return None
    options = json.loads(qrow[0])
    correct_idx = int(qrow[1])
    is_correct = int(selected_index) == correct_idx

    if is_creator:
        c_idx += 1
        if is_correct:
            c_score += 1
    else:
        o_idx += 1
        if is_correct:
            o_score += 1

    just_finished = False
    if opponent_id is not None and c_idx >= total and o_idx >= total:
        status = "finished"
        just_finished = True
        if c_score > o_score:
            winner_id = creator_id
        elif o_score > c_score:
            winner_id = opponent_id
        else:
            winner_id = 0  # Durang

    cur.execute(
        "UPDATE duels SET creator_score = ?, opponent_score = ?, creator_idx = ?, opponent_idx = ?, "
        "status = ?, winner_id = ?, finished_at = CASE WHEN ? THEN ? ELSE finished_at END "
        "WHERE code = ?",
        (c_score, o_score, c_idx, o_idx, status, winner_id, just_finished, now, code),
    )

    if just_finished:
        _add_xp_tx(cur, creator_id, xp_win if winner_id == creator_id else 15,
                   win_delta=1 if winner_id == creator_id else 0, duel_delta=1, now=now)
        _add_xp_tx(cur, opponent_id, xp_win if winner_id == opponent_id else 15,
                   win_delta=1 if winner_id == opponent_id else 0, duel_delta=1, now=now)

    conn.commit()
    conn.close()

    winner_tokens_awarded = 0
    creator_tokens_awarded = 0
    opponent_tokens_awarded = 0
    if just_finished:
        if winner_id and winner_id > 0:
            winner_tokens_awarded = grant_capped_game_tokens(
                connect, add_tokens_fn, winner_id, win_tokens, f"duel_win_{code}",
                daily_token_cap=daily_token_cap,
                source_kind="duel_tok" if daily_source_limit is not None else None,
                source_limit=daily_source_limit,
            )
            if winner_id == creator_id:
                creator_tokens_awarded = winner_tokens_awarded
            else:
                opponent_tokens_awarded = winner_tokens_awarded
        elif draw_tokens > 0:
            creator_tokens_awarded = grant_capped_game_tokens(
                connect, add_tokens_fn, creator_id, draw_tokens, f"duel_draw_{code}",
                daily_token_cap=daily_token_cap,
                source_kind="duel_tok" if daily_source_limit is not None else None,
                source_limit=daily_source_limit,
            )
            opponent_tokens_awarded = grant_capped_game_tokens(
                connect, add_tokens_fn, opponent_id, draw_tokens, f"duel_draw_{code}",
                daily_token_cap=daily_token_cap,
                source_kind="duel_tok" if daily_source_limit is not None else None,
                source_limit=daily_source_limit,
            )

    return {
        "code": code,
        "is_correct": is_correct,
        "correct_answer": options[correct_idx] if 0 <= correct_idx < len(options) else "",
        "my_idx": c_idx if is_creator else o_idx,
        "total": total,
        "creator_id": creator_id,
        "opponent_id": opponent_id,
        "creator_score": c_score,
        "opponent_score": o_score,
        "status": status,
        "just_finished": just_finished,
        "winner_id": winner_id,
        "winner_tokens": winner_tokens_awarded,
        "creator_tokens": creator_tokens_awarded,
        "opponent_tokens": opponent_tokens_awarded,
    }


# ============ GURUH O'YINI ============
def start_group_question(connect: Callable, chat_id: int) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, question_text, photo_file_id, options_json, correct_index "
        "FROM quiz_questions WHERE active = 1 ORDER BY RANDOM() LIMIT 1"
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    now = int(time.time())
    cur.execute(
        "INSERT INTO group_games (chat_id, question_id, answered_by, active, updated_at) VALUES (?, ?, NULL, 1, ?) "
        "ON CONFLICT(chat_id) DO UPDATE SET question_id = excluded.question_id, answered_by = NULL, "
        "active = 1, updated_at = excluded.updated_at",
        (chat_id, row[0], now),
    )
    conn.commit()
    conn.close()
    return {
        "id": row[0],
        "question_text": row[1],
        "photo_file_id": row[2],
        "options": json.loads(row[3]),
        "correct_index": row[4],
    }


def answer_group_question(connect: Callable, add_tokens_fn: Callable, chat_id: int,
                          user_id: int, full_name: str, selected_index: int,
                          reward_tokens: int = 1, xp_reward: int = 15,
                          daily_source_limit: int | None = None,
                          daily_token_cap: int | None = None) -> dict:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT question_id, answered_by, active FROM group_games WHERE chat_id = ?", (chat_id,))
    grow = cur.fetchone()
    if not grow or not grow[2] or grow[1] is not None:
        conn.close()
        return {"status": "closed"}

    qid = grow[0]
    cur.execute("SELECT options_json, correct_index FROM quiz_questions WHERE id = ?", (qid,))
    qrow = cur.fetchone()
    if not qrow:
        conn.close()
        return {"status": "closed"}
    options = json.loads(qrow[0])
    correct_idx = int(qrow[1])
    if int(selected_index) != correct_idx:
        conn.close()
        return {"status": "wrong"}

    cur.execute(
        "UPDATE group_games SET answered_by = ?, active = 0, updated_at = ? "
        "WHERE chat_id = ? AND answered_by IS NULL AND active = 1",
        (user_id, int(time.time()), chat_id),
    )
    if cur.rowcount == 0:
        conn.close()
        return {"status": "closed"}

    clean_name = (full_name or f"ID {user_id}")[:40]
    cur.execute(
        "INSERT INTO group_scores (chat_id, user_id, full_name, score) VALUES (?, ?, ?, 1) "
        "ON CONFLICT(chat_id, user_id) DO UPDATE SET "
        "score = group_scores.score + 1, full_name = excluded.full_name",
        (chat_id, user_id, clean_name),
    )
    _add_xp_tx(cur, user_id, xp_reward, win_delta=1)
    conn.commit()
    conn.close()

    tokens_earned = 0
    cap_reached = False
    if reward_tokens > 0:
        tokens_earned = grant_capped_game_tokens(
            connect, add_tokens_fn, user_id, reward_tokens, "group_game_win",
            daily_token_cap=daily_token_cap,
            source_kind="group_tok" if daily_source_limit is not None else None,
            source_limit=daily_source_limit,
        )
        cap_reached = tokens_earned < reward_tokens

    return {
        "status": "won",
        "winner_id": user_id,
        "winner_name": clean_name,
        "correct_answer": options[correct_idx] if 0 <= correct_idx < len(options) else "",
        "tokens_earned": tokens_earned,
        "token_cap_reached": cap_reached,
        "xp_earned": xp_reward,
    }


def get_group_leaderboard(connect: Callable, chat_id: int, limit: int = 10) -> list[dict]:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, full_name, score FROM group_scores WHERE chat_id = ? ORDER BY score DESC LIMIT ?",
        (chat_id, limit),
    )
    rows = cur.fetchall()
    conn.close()
    return [{"user_id": r[0], "full_name": r[1], "score": r[2]} for r in rows]


def get_global_xp_leaderboard(connect: Callable, limit: int = 10) -> list[dict]:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, xp, wins, duels_played FROM user_xp ORDER BY xp DESC, wins DESC LIMIT ?",
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()
    out = []
    for r in rows:
        rank = get_rank_info(r[1])
        out.append({
            "user_id": r[0],
            "xp": r[1],
            "wins": r[2],
            "duels_played": r[3],
            "rank_emoji": rank["emoji"],
            "rank_title": rank["title"],
        })
    return out


# ============ KINO BATTLE ============
STARTER_BATTLES = [
    ("🚀 Interstellar", "🧠 Muqaddima (Inception)"),
    ("🕷️ O'rgimchak odam", "🦇 Qora ritsar (Batman)"),
    ("🚢 Titanik", "💙 Avatar"),
]


def seed_starter_battles(cur):
    cur.execute("SELECT COUNT(*) FROM kino_battles")
    if cur.fetchone()[0] > 0:
        return
    now = int(time.time())
    for a, b in STARTER_BATTLES:
        cur.execute(
            "INSERT INTO kino_battles (title_a, code_a, title_b, code_b, votes_a, votes_b, active, created_at) "
            "VALUES (?, NULL, ?, NULL, 0, 0, 1, ?)",
            (a, b, now),
        )


def create_battle(connect: Callable, title_a: str, title_b: str,
                  code_a: str | None = None, code_b: str | None = None) -> int:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kino_battles (title_a, code_a, title_b, code_b, votes_a, votes_b, active, created_at) "
        "VALUES (?, ?, ?, ?, 0, 0, 1, ?)",
        (title_a.strip()[:60], code_a, title_b.strip()[:60], code_b, int(time.time())),
    )
    bid = cur.lastrowid
    conn.commit()
    conn.close()
    return bid


def list_active_battles(connect: Callable, limit: int = 10) -> list[dict]:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, title_a, code_a, title_b, code_b, votes_a, votes_b "
        "FROM kino_battles WHERE active = 1 ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "id": r[0], "title_a": r[1], "code_a": r[2],
            "title_b": r[3], "code_b": r[4], "votes_a": r[5], "votes_b": r[6],
        }
        for r in rows
    ]


def get_next_battle_for_user(connect: Callable, user_id: int) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT b.id, b.title_a, b.code_a, b.title_b, b.code_b, b.votes_a, b.votes_b "
        "FROM kino_battles b WHERE b.active = 1 AND b.id NOT IN ("
        "  SELECT battle_id FROM battle_votes WHERE user_id = ?"
        ") ORDER BY b.id DESC LIMIT 1",
        (user_id,),
    )
    row = cur.fetchone()
    if not row:
        cur.execute(
            "SELECT id, title_a, code_a, title_b, code_b, votes_a, votes_b "
            "FROM kino_battles WHERE active = 1 ORDER BY id DESC LIMIT 1"
        )
        row = cur.fetchone()
        already_voted = row is not None
    else:
        already_voted = False
    conn.close()
    if not row:
        return None
    return {
        "id": row[0], "title_a": row[1], "code_a": row[2],
        "title_b": row[3], "code_b": row[4], "votes_a": row[5], "votes_b": row[6],
        "already_voted": already_voted,
    }


def vote_battle(connect: Callable, user_id: int, battle_id: int, choice: str,
                xp_reward: int = 5) -> dict | None:
    if choice not in ("a", "b"):
        return None
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM battle_votes WHERE battle_id = ? AND user_id = ?", (battle_id, user_id))
    if cur.fetchone():
        conn.close()
        return None
    col = "votes_a" if choice == "a" else "votes_b"
    cur.execute(f"UPDATE kino_battles SET {col} = {col} + 1 WHERE id = ?", (battle_id,))
    if cur.rowcount == 0:
        conn.close()
        return None
    cur.execute(
        "INSERT INTO battle_votes (battle_id, user_id, choice, voted_at) VALUES (?, ?, ?, ?)",
        (battle_id, user_id, choice, now),
    )
    _add_xp_tx(cur, user_id, xp_reward, now=now)
    cur.execute(
        "SELECT title_a, code_a, title_b, code_b, votes_a, votes_b FROM kino_battles WHERE id = ?",
        (battle_id,),
    )
    r = cur.fetchone()
    conn.commit()
    conn.close()
    return {
        "id": battle_id,
        "title_a": r[0], "code_a": r[1],
        "title_b": r[2], "code_b": r[3],
        "votes_a": r[4], "votes_b": r[5],
        "choice": choice,
        "xp_earned": xp_reward,
    }


def delete_battle(connect: Callable, battle_id: int) -> bool:
    conn = connect()
    cur = conn.cursor()
    cur.execute("UPDATE kino_battles SET active = 0 WHERE id = ?", (battle_id,))
    ok = cur.rowcount > 0
    conn.commit()
    conn.close()
    return ok
