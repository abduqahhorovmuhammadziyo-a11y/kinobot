"""2-bosqich funksiyalari (viktorina, streak, sharhlar, TMDB parser) uchun avtotestlar."""

import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta

import db
from services.tmdb import parse_tmdb_details


class Stage2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage2.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_starter_quizzes_and_answering(self):
        self.assertGreaterEqual(db.count_active_quizzes(), 5)
        q = db.get_next_quiz_for_user(100)
        self.assertIsNotNone(q)

        # To'g'ri javob berish -> +1 token
        res = db.submit_quiz_answer(100, q["id"], q["correct_index"], reward_tokens=1, streak_bonus=2)
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["tokens_earned"], 1)
        self.assertEqual(res["streak"], 1)
        self.assertEqual(db.get_tokens(100), 1)

        # Qayta javob berish bloklanishi kerak
        dup = db.submit_quiz_answer(100, q["id"], q["correct_index"])
        self.assertIsNone(dup)

    def test_five_day_streak_bonus_and_leaderboard(self):
        qid = db.add_quiz_question(
            "🖼 Kadr qaysi kinodan?",
            ["A", "B", "C", "D"],
            2,
            photo_file_id="photo_123",
            movie_code="1001",
        )
        # Foydalanuvchida kecha tugagan 4 kunlik streak bor deb simulyatsiya qilamiz
        uz_tz = timezone(timedelta(hours=5))
        yesterday = (datetime.now(uz_tz) - timedelta(days=1)).strftime("%Y-%m-%d")
        conn = db.connect()
        conn.execute(
            "INSERT INTO user_streaks (user_id, current_streak, best_streak, last_play_day, total_correct, total_played) "
            "VALUES (?, 4, 4, ?, 4, 4)",
            (200, yesterday),
        )
        conn.commit()
        conn.close()

        res = db.submit_quiz_answer(200, qid, 2, reward_tokens=1, streak_bonus=2)
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["streak"], 5)
        self.assertEqual(res["bonus_earned"], 2)
        self.assertEqual(res["movie_code"], "1001")
        self.assertEqual(db.get_tokens(200), 3)  # 1 + 2 bonus

        top = db.get_quiz_leaderboard(5)
        self.assertGreaterEqual(len(top), 1)
        self.assertEqual(top[0]["user_id"], 200)

    def test_reviews_crud(self):
        self.assertTrue(db.save_review(77, "movie", "1001", "Juda zo'r kino ekan!"))
        self.assertEqual(db.count_reviews("movie", "1001"), 1)
        revs = db.get_reviews("movie", "1001")
        self.assertEqual(revs[0]["review"], "Juda zo'r kino ekan!")

    def test_tmdb_details_parser(self):
        movie_payload = {
            "title": "Inception",
            "release_date": "2010-07-16",
            "genres": [{"name": "Fantastika"}, {"name": "Jangari"}],
            "production_countries": [{"name": "United States of America"}],
            "original_language": "en",
            "vote_average": 8.36,
            "runtime": 148,
            "overview": "Dream heist thriller.",
            "poster_path": "/abc.jpg",
        }
        parsed = parse_tmdb_details(movie_payload, kind="movie")
        self.assertEqual(parsed["title"], "Inception")
        self.assertEqual(parsed["year"], 2010)
        self.assertEqual(parsed["rating_imdb"], 8.4)
        self.assertEqual(parsed["duration_min"], 148)
        self.assertEqual(parsed["language"], "Inglizcha")
        self.assertTrue(parsed["poster_url"].endswith("/abc.jpg"))
        self.assertIn("Inception", parsed["info"])

        series_payload = {
            "name": "Dark",
            "first_air_date": "2017-12-01",
            "genres": [{"name": "Sci-Fi"}],
            "production_countries": [{"name": "Germany"}],
            "original_language": "de",
            "vote_average": 8.7,
            "episode_run_time": [55],
            "number_of_seasons": 3,
            "overview": "Time travel mystery.",
            "poster_path": "/dark.jpg",
        }
        parsed_s = parse_tmdb_details(series_payload, kind="series")
        self.assertEqual(parsed_s["title"], "Dark")
        self.assertEqual(parsed_s["seasons_count"], 3)
        self.assertEqual(parsed_s["language"], "Nemischa")


if __name__ == "__main__":
    unittest.main()
