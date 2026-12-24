"""13-bosqich: Har kuni 08:00 Gemini kun ma'lumoti + kinotavsiya servisi, DB va admin panel testlari."""

import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

import db
from handlers import daily_digest as dd_handler
from services import daily_digest as dd
from services.hooks import hooks


def _gemini_resp(obj: dict) -> dict:
    return {
        "steps": [
            {
                "type": "model_output",
                "content": [
                    {"type": "text", "text": json.dumps(obj, ensure_ascii=False)}
                ],
            }
        ]
    }


class Stage13DailyDigestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage13.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()
        self._old_bot_username = hooks.bot_username
        hooks.bot_username = "uzfilm52_bot"

    def tearDown(self):
        db.DB_NAME = self._old_db
        hooks.bot_username = self._old_bot_username
        self.tmp.cleanup()

    def test_uz_date_and_window(self):
        dt_0800 = datetime(2026, 3, 21, 8, 0, tzinfo=dd.UZ_TZ)
        dt_0845 = datetime(2026, 3, 21, 8, 45, tzinfo=dd.UZ_TZ)
        dt_0759 = datetime(2026, 3, 21, 7, 59, tzinfo=dd.UZ_TZ)
        dt_1000 = datetime(2026, 3, 21, 10, 0, tzinfo=dd.UZ_TZ)
        dt_1900 = datetime(2026, 3, 21, 19, 0, tzinfo=dd.UZ_TZ)

        self.assertEqual(dd.format_uz_date(dt_0800), "21-mart, 2026 (shanba)")
        self.assertTrue(dd.is_in_digest_window(dt_0800, 8, 0, 120))
        self.assertTrue(dd.is_in_digest_window(dt_0845, 8, 0, 120))
        self.assertFalse(dd.is_in_digest_window(dt_0759, 8, 0, 120))
        self.assertFalse(dd.is_in_digest_window(dt_1000, 8, 0, 120))
        self.assertFalse(dd.is_in_digest_window(dt_1900, 8, 0, 120))

    def test_special_day_includes_day_info_and_movie(self):
        catalog = [
            {"kind": "movie", "code": "1001", "title": "Navro'z", "year": 2020, "genres": "Drama", "rating_imdb": 8.2, "views": 50, "premium_level": 0},
            {"kind": "movie", "code": "1002", "title": "Interstellar", "year": 2014, "genres": "Fantastika", "rating_imdb": 8.7, "views": 90, "premium_level": 0},
        ]
        captured = []

        def fake_post(url, payload, headers, timeout=35):
            captured.append(payload)
            return _gemini_resp({
                "is_special_day": True,
                "day_title": "Navro'z bayrami",
                "day_info": "Bugun bahorgi tengkunlik va yangilanish bayrami nishonlanadi.",
                "code": "1001",
                "recommendation_text": "Bayramona kayfiyat uchun aynan shu filmni tomosha qiling!",
            })

        dt = datetime(2026, 3, 21, 8, 0, tzinfo=dd.UZ_TZ)
        with patch("services.daily_digest._http_post_json", side_effect=fake_post):
            res = dd.generate_daily_recommendation(catalog, dt=dt, api_key="test-key", use_search=True)

        self.assertIsNotNone(res)
        self.assertTrue(res["is_special_day"])
        self.assertTrue(res["used_search"])
        self.assertEqual(captured[0].get("tools"), [{"type": "google_search"}])
        self.assertEqual(res["code"], "1001")

        html = dd.build_daily_digest_html(res, catalog[0], "1001", kind="movie", bot_username="uzfilm52_bot")
        self.assertIn("Navro&#x27;z bayrami", html)
        self.assertIn("bahorgi tengkunlik", html)
        self.assertIn("Bugungi kino-tavsiya", html)
        self.assertIn("<code>1001</code>", html)
        self.assertIn("@uzfilm52_bot", html)
        self.assertLessEqual(len(html), 1024)

    def test_ordinary_day_sends_only_movie_recommendation(self):
        catalog = [
            {"kind": "movie", "code": "1001", "title": "Inception", "year": 2010, "genres": "Triller", "rating_imdb": 8.8, "views": 80, "premium_level": 0},
        ]
        fake = _gemini_resp({
            "is_special_day": False,
            "day_title": "",
            "day_info": "",
            "code": "1001",
            "recommendation_text": "Tush ichidagi tush haqida hayajonli film — tongni qiziqarli boshlang!",
        })
        dt = datetime(2026, 12, 24, 8, 0, tzinfo=dd.UZ_TZ)
        with patch("services.daily_digest._http_post_json", return_value=fake):
            res = dd.generate_daily_recommendation(catalog, dt=dt, api_key="test-key", use_search=False)

        self.assertIsNotNone(res)
        self.assertFalse(res["is_special_day"])
        self.assertEqual(res["day_title"], "")
        self.assertEqual(res["day_info"], "")

        html = dd.build_daily_digest_html(res, catalog[0], "1001", kind="movie", bot_username="uzfilm52_bot")
        self.assertNotIn("🎉", html)
        self.assertNotIn("📅", html)
        self.assertIn("Bugungi kino-tavsiya", html)
        self.assertIn("Inception", html)
        self.assertIn("<code>1001</code>", html)

    def test_search_failure_falls_back_and_bad_code_picks_fresh_catalog_item(self):
        catalog = [
            {"kind": "movie", "code": "1001", "title": "Old Pick", "year": 2010, "genres": "Drama", "rating_imdb": 9.0, "views": 100, "premium_level": 0},
            {"kind": "movie", "code": "1002", "title": "Fresh Pick", "year": 2022, "genres": "Komediya", "rating_imdb": 8.1, "views": 40, "premium_level": 0},
            {"kind": "movie", "code": "1003", "title": "Third Pick", "year": 2021, "genres": "Jangari", "rating_imdb": 7.5, "views": 20, "premium_level": 0},
            {"kind": "movie", "code": "1004", "title": "Fourth Pick", "year": 2023, "genres": "Fantastika", "rating_imdb": 7.9, "views": 30, "premium_level": 0},
        ]
        calls = []

        def fake_post(url, payload, headers, timeout=35):
            calls.append(bool(payload.get("tools")))
            if payload.get("tools"):
                raise RuntimeError("google_search not allowed")
            return _gemini_resp({
                "is_special_day": False,
                "day_title": "Ignore me",
                "day_info": "",
                "code": "9999",
                "recommendation_text": "Zo'r tanlov!",
            })

        with patch("services.daily_digest._http_post_json", side_effect=fake_post):
            res = dd.generate_daily_recommendation(catalog, recent_codes={"1001"}, api_key="test-key", use_search=True)

        self.assertEqual(calls, [True, False])
        self.assertFalse(res["used_search"])
        self.assertFalse(res["is_special_day"])
        self.assertEqual(res["code"], "1002")

    def test_caption_limit_and_escaping(self):
        digest = {
            "date_label": "24-dekabr, 2026 (payshanba)",
            "is_special_day": True,
            "day_title": "Katta <Bayram> & Tantana",
            "day_info": "A " * 400,
            "recommendation_text": "B " * 400,
        }
        item = {"title": "Film <1> & 2", "year": 2025, "genres": "Drama", "rating_imdb": 8.5, "premium_level": 1}
        html = dd.build_daily_digest_html(digest, item, "1050", kind="movie", bot_username="uzfilm52_bot", max_len=1024)
        self.assertLessEqual(len(html), 1024)
        self.assertIn("&lt;Bayram&gt;", html)
        self.assertIn("<code>1050</code>", html)
        self.assertIn("@uzfilm52_bot", html)

    def test_db_settings_and_digest_log(self):
        self.assertTrue(db.is_daily_digest_enabled(True))
        db.set_daily_digest_enabled(False)
        self.assertFalse(db.is_daily_digest_enabled(True))
        db.set_daily_digest_enabled(True)
        self.assertTrue(db.is_daily_digest_enabled(False))

        self.assertFalse(db.has_daily_digest_sent("2026-12-24"))
        db.record_daily_digest("2026-12-24", "1051", True, sent_users=12, failed_users=1, sent_channels=2)
        self.assertTrue(db.has_daily_digest_sent("2026-12-24"))
        self.assertIn("1051", db.get_recent_digest_codes(days=14))

        text = dd_handler._panel_text()
        self.assertIn("Kunlik AI Kinotavsiya", text)
        self.assertIn("Bugun yuborilgan", text)


if __name__ == "__main__":
    unittest.main()
