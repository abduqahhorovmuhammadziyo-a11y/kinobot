"""0 va 1-bosqich funksiyalari uchun avtotestlar."""

import os
import sqlite3
import tempfile
import unittest

import db
from services.metadata import parse_info_metadata, format_card_badges


class Stage1Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_kinobot.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_metadata_parsing_and_badges(self):
        info = (
            "🎬 <b>Interstellar</b>\n"
            "📅 Yili: 2014\n"
            "🎭 Janri: Fantastika, Drama\n"
            "🌐 Tili: O'zbekcha\n"
            "⭐ IMDb: 8.7\n"
            "⏱ 169 daq"
        )
        meta = parse_info_metadata(info, "1001")
        self.assertEqual(meta["title"], "Interstellar")
        self.assertEqual(meta["year"], 2014)
        self.assertIn("Fantastika", meta["genres"])
        self.assertEqual(meta["language"], "O'zbekcha")
        self.assertEqual(meta["rating_imdb"], 8.7)
        self.assertEqual(meta["duration_min"], 169)

        badges = format_card_badges(
            {"year": 2014, "genres": "Fantastika", "language": "O'zbekcha", "rating_imdb": 8.7, "views": 12},
            {"avg": 4.5, "count": 2},
        )
        self.assertIn("2014", badges)
        self.assertIn("4.5/5 (2)", badges)

    def test_legacy_db_migration_and_backfill(self):
        legacy_path = os.path.join(self.tmp.name, "legacy.db")
        conn = sqlite3.connect(legacy_path)
        conn.executescript(
            """
            CREATE TABLE movies (
                code TEXT PRIMARY KEY,
                video_file_id TEXT NOT NULL,
                info TEXT NOT NULL,
                added_date TEXT DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO movies (code, video_file_id, info)
            VALUES ('777', 'vid_1', '🎬 Inception\n📅 Yili: 2010\n🎭 Janri: Fantastika\n⭐ IMDb: 8.8');
            """
        )
        conn.commit()
        conn.close()

        db.DB_NAME = legacy_path
        db.init_db()
        movie = db.get_movie("777")
        self.assertIsNotNone(movie)
        self.assertEqual(movie["title"], "Inception")
        self.assertEqual(movie["year"], 2010)
        self.assertEqual(movie["rating_imdb"], 8.8)

    def test_watch_history_and_adjacent_episodes(self):
        db.add_series("2001", "p1", "📺 Dark\n📅 Yili: 2020\n🎭 Janri: Fantastika, Triller\n🌐 Tili: O'zbekcha", 2)
        db.add_episode("2001", 1, 1, "v11")
        db.add_episode("2001", 1, 2, "v12")
        db.add_episode("2001", 2, 1, "v21")

        # 1-mavsum 2-qism ko'rilganda oldingi (1,1) va keyingi (2,1) mavsum chegarasidan o'tishi kerak
        adj = db.get_adjacent_episodes("2001", 1, 2)
        self.assertEqual(adj["prev"], (1, 1))
        self.assertEqual(adj["next"], (2, 1))

        db.record_watch(555, "series", "2001", 1, 2)
        # Kartochka qayta ochilganda (0, 0) oldingi (1, 2) holatini o'chirib yubormasligi kerak
        db.record_watch(555, "series", "2001", 0, 0)
        last = db.get_last_watched_for_series(555, "2001")
        self.assertEqual((last["season"], last["episode"]), (1, 2))

        overall = db.get_last_watched(555)
        self.assertEqual(overall["code"], "2001")
        self.assertEqual(overall["episode"], 2)

    def test_ratings_subscriptions_and_filters(self):
        db.add_movie("101", "p1", "v1", "🎬 Matrix\n📅 Yili: 2023\n🎭 Janri: Fantastika, Jangari\n🌐 Tili: O'zbekcha\n⭐ IMDb: 8.5")
        db.add_movie("102", "p2", "v2", "🎬 Mask\n📅 Yili: 2015\n🎭 Janri: Komediya\n🌐 Tili: Ruscha\n⭐ IMDb: 6.9")

        st1 = db.set_rating(1, "movie", "101", 5)
        st2 = db.set_rating(2, "movie", "101", 4)
        self.assertEqual(st2["count"], 2)
        self.assertAlmostEqual(st2["avg"], 4.5)
        self.assertEqual(st1["user_score"], 5)

        self.assertTrue(db.toggle_content_subscription(10, "movie", "101"))
        self.assertTrue(db.is_content_subscribed(10, "movie", "101"))
        self.assertEqual(db.get_content_subscribers("movie", "101"), [10])
        self.assertFalse(db.toggle_content_subscription(10, "movie", "101"))

        res = db.filter_content(kind="movie", genre="fantastika", year_bucket="2023", lang="ozbek")
        self.assertEqual(res["total"], 1)
        self.assertEqual(res["items"][0]["code"], "101")

        mood_picks = db.get_mood_recommendations("adrenaline", kind="movie", limit=3)
        self.assertEqual(mood_picks[0]["code"], "101")

        sim = db.get_similar_content("movie", "101", limit=3)
        self.assertEqual(len(sim), 1)
        self.assertEqual(sim[0]["code"], "102")


if __name__ == "__main__":
    unittest.main()
