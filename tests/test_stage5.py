"""5-bosqich (Aqlli qidiruv, Reaksiya, Kino Battle, Pasport PNG, Homiy-obuna) testlari."""

import os
import tempfile
import unittest

import db
from services.passport import generate_passport_png


class Stage5Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage5.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_cyrillic_and_fuzzy_search(self):
        db.add_movie("101", "p1", "v1", "🎬 Avatar\n📅 Yili: 2009\n🎭 Janri: Fantastika")
        db.add_movie("102", "p2", "v2", "🎬 O'rgimchak odam\n📅 Yili: 2021\n🎭 Janri: Jangari")

        # Kirillcha so'rov
        res_cyr = db.search_content("аватар")
        self.assertEqual(len(res_cyr), 1)
        self.assertEqual(res_cyr[0]["code"], "101")

        # Apostrofsiz va xatoli so'rov
        res_apost = db.search_content("orgimchak")
        self.assertEqual(len(res_apost), 1)
        self.assertEqual(res_apost[0]["code"], "102")

        res_typo = db.search_content("avatr")
        self.assertEqual(len(res_typo), 1)
        self.assertEqual(res_typo[0]["code"], "101")

    def test_rating_is_new_and_episode_reactions(self):
        r1 = db.set_rating(11, "movie", "101", 5)
        self.assertTrue(r1["is_new"])
        r2 = db.set_rating(11, "movie", "101", 4)
        self.assertFalse(r2["is_new"])

        s1 = db.toggle_episode_reaction(11, "2001", 1, 1, 1)
        self.assertEqual((s1["likes"], s1["dislikes"], s1["user_reaction"]), (1, 0, 1))

        # Qayta bossa olib tashlanadi
        s2 = db.toggle_episode_reaction(11, "2001", 1, 1, 1)
        self.assertEqual((s2["likes"], s2["dislikes"], s2["user_reaction"]), (0, 0, 0))

        # Dislike bosilsa 1 ta dislike bo'ladi
        s3 = db.toggle_episode_reaction(12, "2001", 1, 1, -1)
        self.assertEqual((s3["likes"], s3["dislikes"], s3["user_reaction"]), (0, 1, -1))

    def test_kino_battle_lifecycle(self):
        battles = db.list_active_battles()
        self.assertGreaterEqual(len(battles), 3)

        bid = db.create_battle("Matrix", "Inception", code_a="101", code_b="102")
        nxt = db.get_next_battle_for_user(901)
        self.assertEqual(nxt["id"], bid)
        self.assertFalse(nxt["already_voted"])

        voted = db.vote_battle(901, bid, "a", xp_reward=5)
        self.assertIsNotNone(voted)
        self.assertEqual(voted["votes_a"], 1)
        self.assertEqual(db.get_user_game_profile(901)["xp"], 5)

        # Takroriy ovoz bloklanadi
        self.assertIsNone(db.vote_battle(901, bid, "b"))

        self.assertTrue(db.delete_battle(bid))
        ids = [b["id"] for b in db.list_active_battles()]
        self.assertNotIn(bid, ids)

    def test_passport_png_generation(self):
        db.add_xp(777, 120, win_delta=4)
        db.grant_premium(777, 15, 1)
        png = generate_passport_png(777, "Ziyovuddin")
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(png), 5000)


if __name__ == "__main__":
    unittest.main()
