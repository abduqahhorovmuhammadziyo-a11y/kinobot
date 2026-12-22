"""Kino viktorina ("Kadrdan kinoni top"), kunlik streak va foydalanuvchi sharhlari."""

import json
import time
from datetime import datetime, timezone, timedelta
from typing import Callable

UZ_TZ = timezone(timedelta(hours=5))

STARTER_QUIZZES = [
    {
        "question_text": "💬 Qaysi mashhur filmda «Men unga rad etib bo'lmaydigan taklif beraman» iborasi aytiladi?",
        "options": ["Cho'qintirgan ota (The Godfather)", "Chandiq yuz (Scarface)", "Shoushenkdan qochish", "Yashil milya"],
        "correct_index": 0,
    },
    {
        "question_text": "🚀 Qaysi filmda qahramonlar qora tuynuk orqali boshqa galaktikaga sayohat qilib, vaqt sekinlashishi bilan to'qnash keladi?",
        "options": ["Gravitatsiya", "Interstellar", "Marslik", "Avatar"],
        "correct_index": 1,
    },
    {
        "question_text": "🧠 «Tush ichidagi tush» g'oyasi va aylanuvchi pirildoq (totem) qaysi filmda asosiy o'rin tutadi?",
        "options": ["Matritsa", "Muqaddima (Inception)", "Orol (Shutter Island)", "Prestij"],
        "correct_index": 1,
    },
    {
        "question_text": "🎭 O'zbek klassik kinosida «Suyunchi» filmidagi qattiqqo'l buvi rolini qaysi buyuk aktrisa ijro etgan?",
        "options": ["Zaynab Sadriyeva", "Lutfixonim Sarimsoqova", "Yayra Abdullayeva", "Rixsi Ibrohimova"],
        "correct_index": 0,
    },
    {
        "question_text": "🦇 «Nega yiqilamiz? Qayta o'rnimizdan turishni o'rganish uchun!» — bu so'zlar qaysi trilogiyadan?",
        "options": ["O'rgimchak odam", "Qasoskorlar", "Qora ritsar (Batman)", "Temir odam"],
        "correct_index": 2,
    },
]


def seed_starter_quizzes(cur):
    cur.execute("SELECT COUNT(*) FROM quiz_questions")
    if cur.fetchone()[0] > 0:
        return
    now = int(time.time())
    for item in STARTER_QUIZZES:
        cur.execute(
            "INSERT INTO quiz_questions (question_text, photo_file_id, options_json, correct_index, movie_code, active, created_at) "
            "VALUES (?, NULL, ?, ?, NULL, 1, ?)",
            (item["question_text"], json.dumps(item["options"], ensure_ascii=False), item["correct_index"], now),
        )


def add_quiz_question(connect: Callable, question_text: str, options: list[str],
                      correct_index: int, photo_file_id: str | None = None,
                      movie_code: str | None = None) -> int:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO quiz_questions (question_text, photo_file_id, options_json, correct_index, movie_code, active, created_at) "
        "VALUES (?, ?, ?, ?, ?, 1, ?)",
        (
            question_text,
            photo_file_id,
            json.dumps(options, ensure_ascii=False),
            int(correct_index),
            movie_code,
            int(time.time()),
        ),
    )
    qid = cur.lastrowid
    conn.commit()
    conn.close()
    return qid


def count_active_quizzes(connect: Callable) -> int:
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM quiz_questions WHERE active = 1")
    total = cur.fetchone()[0]
    conn.close()
    return total


def get_next_quiz_for_user(connect: Callable, user_id: int) -> dict | None:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT q.id, q.question_text, q.photo_file_id, q.options_json, q.correct_index, q.movie_code "
        "FROM quiz_questions q "
        "WHERE q.active = 1 AND q.id NOT IN ("
        "  SELECT question_id FROM quiz_attempts WHERE user_id = ?"
        ") ORDER BY q.id DESC LIMIT 1",
        (user_id,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "id": row[0],
        "question_text": row[1],
        "photo_file_id": row[2],
        "options": json.loads(row[3]),
        "correct_index": row[4],
        "movie_code": row[5],
    }


def _today_str(ts: int | None = None) -> str:
    dt = datetime.fromtimestamp(ts or int(time.time()), UZ_TZ)
    return dt.strftime("%Y-%m-%d")


def _yesterday_str(ts: int | None = None) -> str:
    dt = datetime.fromtimestamp(ts or int(time.time()), UZ_TZ) - timedelta(days=1)
    return dt.strftime("%Y-%m-%d")


def submit_quiz_answer(connect: Callable, add_tokens_fn: Callable, user_id: int,
                       question_id: int, selected_index: int,
                       reward_tokens: int = 1, streak_bonus: int = 2,
                       daily_source_limit: int | None = None,
                       daily_token_cap: int | None = None) -> dict | None:
    """Viktorina javobini tekshiradi, streak va token hisoblaydi. Allaqachon javob berilgan bo'lsa None."""
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute("BEGIN IMMEDIATE")
    cur.execute(
        "SELECT options_json, correct_index, movie_code FROM quiz_questions WHERE id = ?",
        (question_id,),
    )
    qrow = cur.fetchone()
    if not qrow:
        conn.close()
        return None
    options = json.loads(qrow[0])
    correct_index = int(qrow[1])
    movie_code = qrow[2]
    is_correct = 1 if int(selected_index) == correct_index else 0

    cur.execute(
        "INSERT OR IGNORE INTO quiz_attempts (user_id, question_id, selected_index, is_correct, answered_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, question_id, int(selected_index), is_correct, now),
    )
    if cur.rowcount == 0:
        conn.rollback()
        conn.close()
        return None

    today = _today_str(now)
    yesterday = _yesterday_str(now)
    cur.execute(
        "SELECT current_streak, best_streak, last_play_day, total_correct, total_played "
        "FROM user_streaks WHERE user_id = ?",
        (user_id,),
    )
    srow = cur.fetchone()
    if srow:
        cur_streak, best_streak, last_day, total_correct, total_played = srow
        if last_day == today:
            new_streak = cur_streak
            streak_advanced = False
        elif last_day == yesterday:
            new_streak = cur_streak + 1
            streak_advanced = True
        else:
            new_streak = 1
            streak_advanced = True
        new_best = max(best_streak, new_streak)
        new_correct = total_correct + is_correct
        new_played = total_played + 1
    else:
        new_streak = 1
        new_best = 1
        streak_advanced = True
        new_correct = is_correct
        new_played = 1

    cur.execute(
        "INSERT INTO user_streaks (user_id, current_streak, best_streak, last_play_day, total_correct, total_played) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET "
        "current_streak = excluded.current_streak, best_streak = excluded.best_streak, "
        "last_play_day = excluded.last_play_day, total_correct = excluded.total_correct, "
        "total_played = excluded.total_played",
        (user_id, new_streak, new_best, today, new_correct, new_played),
    )
    conn.commit()
    conn.close()

    tokens_earned = 0
    bonus_earned = 0
    cap_reached = False
    if is_correct:
        from database.games import grant_capped_game_tokens
        tokens_earned = grant_capped_game_tokens(
            connect, add_tokens_fn, user_id, reward_tokens, "quiz_correct",
            daily_token_cap=daily_token_cap,
            source_kind="quiz_tok" if daily_source_limit is not None else None,
            source_limit=daily_source_limit,
        )
        cap_reached = tokens_earned < reward_tokens
        if streak_advanced and new_streak > 0 and new_streak % 5 == 0 and streak_bonus > 0:
            if daily_token_cap is not None or daily_source_limit is not None:
                bonus_earned = grant_capped_game_tokens(
                    connect, add_tokens_fn, user_id, streak_bonus, f"quiz_streak_{new_streak}",
                    daily_token_cap=daily_token_cap,
                )
            else:
                bonus_earned = streak_bonus
                add_tokens_fn(user_id, streak_bonus, f"quiz_streak_{new_streak}")

    return {
        "is_correct": bool(is_correct),
        "correct_index": correct_index,
        "correct_answer": options[correct_index] if 0 <= correct_index < len(options) else "",
        "movie_code": movie_code,
        "streak": new_streak,
        "best_streak": new_best,
        "total_correct": new_correct,
        "total_played": new_played,
        "tokens_earned": tokens_earned,
        "bonus_earned": bonus_earned,
        "token_cap_reached": cap_reached,
    }


def get_user_quiz_stats(connect: Callable, user_id: int) -> dict:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT current_streak, best_streak, last_play_day, total_correct, total_played "
        "FROM user_streaks WHERE user_id = ?",
        (user_id,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"streak": 0, "best_streak": 0, "last_play_day": None, "total_correct": 0, "total_played": 0}
    return {
        "streak": row[0],
        "best_streak": row[1],
        "last_play_day": row[2],
        "total_correct": row[3],
        "total_played": row[4],
    }


def get_quiz_leaderboard(connect: Callable, limit: int = 10) -> list[dict]:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, total_correct, total_played, current_streak, best_streak "
        "FROM user_streaks ORDER BY total_correct DESC, best_streak DESC LIMIT ?",
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()
    return [
        {
            "user_id": r[0],
            "total_correct": r[1],
            "total_played": r[2],
            "streak": r[3],
            "best_streak": r[4],
        }
        for r in rows
    ]


def save_review(connect: Callable, user_id: int, kind: str, code: str, review: str) -> bool:
    clean = (review or "").strip()[:300]
    if not clean:
        return False
    now = int(time.time())
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO ratings (user_id, kind, code, score, review, updated_at) VALUES (?, ?, ?, 5, ?, ?) "
        "ON CONFLICT(user_id, kind, code) DO UPDATE SET "
        "review = excluded.review, updated_at = excluded.updated_at",
        (user_id, kind, code, clean, now),
    )
    conn.commit()
    conn.close()
    return True


def get_reviews(connect: Callable, kind: str, code: str, limit: int = 10) -> list[dict]:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT user_id, score, review, updated_at FROM ratings "
        "WHERE kind = ? AND code = ? AND review IS NOT NULL AND review != '' "
        "ORDER BY updated_at DESC LIMIT ?",
        (kind, code, limit),
    )
    rows = cur.fetchall()
    conn.close()
    return [
        {"user_id": r[0], "score": r[1], "review": r[2], "updated_at": r[3]}
        for r in rows
    ]


def count_reviews(connect: Callable, kind: str, code: str) -> int:
    conn = connect()
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*) FROM ratings WHERE kind = ? AND code = ? AND review IS NOT NULL AND review != ''",
        (kind, code),
    )
    total = cur.fetchone()[0]
    conn.close()
    return total
