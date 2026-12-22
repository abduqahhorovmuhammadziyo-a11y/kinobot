"""10-bosqich: TMDB EN qidiruv, quiz token limiti, chegirmali promokod, e'lon kanallari, avto footer va inline ulashish."""

import os
import tempfile
import unittest
from unittest.mock import patch

import config
import db
from keyboards.modern import movie_keyboard, seasons_keyboard
from services.metadata import append_movie_footer, parse_info_metadata
from services.tmdb import _search_tmdb_candidates_sync
from services.translator import translate_query_to_en


class Stage10UpdatesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage10.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_uzbek_query_translated_to_english_for_tmdb_search(self):
        with patch("services.translator.translate_with_google", return_value="Spider-Man") as mock_gt:
            en = translate_query_to_en("O'rgimchak odam", gemini_api_key="")
            self.assertEqual(en, "Spider-Man")
            mock_gt.assert_called_once()

        called_queries = []

        def fake_http(req, timeout=10):
            called_queries.append(req.full_url)
            if "Spider-Man" in req.full_url:
                return {
                    "results": [
                        {
                            "id": 557,
                            "title": "Spider-Man",
                            "original_title": "Spider-Man",
                            "release_date": "2002-05-01",
                            "vote_average": 7.3,
                            "poster_path": "/spidey.jpg",
                        }
                    ]
                }
            return {"results": []}

        with patch("services.tmdb.translate_query_to_en", return_value="Spider-Man"), \
             patch("services.tmdb._http_get_json", side_effect=fake_http):
            cands = _search_tmdb_candidates_sync("O'rgimchak odam", kind="movie", api_key="test_key")
            self.assertEqual(len(cands), 1)
            self.assertEqual(cands[0]["id"], 557)
            self.assertEqual(cands[0]["search_query"], "Spider-Man")
            self.assertTrue(any("Spider-Man" in url for url in called_queries))

    def test_tmdb_search_falls_back_to_original_query(self):
        def fake_http(req, timeout=10):
            if "Shum" in req.full_url:
                return {
                    "results": [
                        {"id": 999, "title": "Shum bola", "original_title": "Shum bola", "release_date": "1977-01-01"}
                    ]
                }
            return {"results": []}

        with patch("services.tmdb.translate_query_to_en", return_value="Naughty Boy"), \
             patch("services.tmdb._http_get_json", side_effect=fake_http):
            cands = _search_tmdb_candidates_sync("Shum bola", kind="movie", api_key="test_key")
            self.assertEqual(len(cands), 1)
            self.assertEqual(cands[0]["title"], "Shum bola")
            self.assertEqual(cands[0]["search_query"], "Shum bola")

    def test_quiz_daily_source_token_limit_and_streak_cap(self):
        self.assertEqual(config.QUIZ_DAILY_TOKEN_LIMIT, 1)
        uid = 701
        q1 = db.get_next_quiz_for_user(uid)
        r1 = db.submit_quiz_answer(
            uid, q1["id"], q1["correct_index"],
            reward_tokens=1, daily_source_limit=1, daily_token_cap=5,
        )
        self.assertEqual(r1["tokens_earned"], 1)

        # 2-savol -> token limiti tugagan (0 token)
        q2 = db.get_next_quiz_for_user(uid)
        r2 = db.submit_quiz_answer(
            uid, q2["id"], q2["correct_index"],
            reward_tokens=1, daily_source_limit=1, daily_token_cap=5,
        )
        self.assertEqual(r2["tokens_earned"], 0)
        self.assertTrue(r2["token_cap_reached"])

        # Emoji ham shu kunlik savol limitiga bo'ysunadi
        p1 = db.get_next_emoji_puzzle(uid)
        ep = db.submit_emoji_answer(
            uid, p1["id"], p1["correct_index"],
            reward_tokens=1, daily_source_limit=1, daily_token_cap=5,
        )
        self.assertEqual(ep["tokens_earned"], 0)
        self.assertEqual(db.get_tokens(uid), 1)

    def test_discount_promo_codes_30_50_70(self):
        self.assertEqual(db.calc_discounted_price(15000, 30, minimum=100), 10500)
        self.assertEqual(db.calc_discounted_price(15000, 50, minimum=100), 7500)
        self.assertEqual(db.calc_discounted_price(15000, 70, minimum=100), 4500)

        saved = db.create_promo_code("super50", max_uses=2, discount_percent=50)
        self.assertEqual(saved, "SUPER50")
        promos = db.list_promo_codes()
        self.assertEqual(promos[0]["discount_percent"], 50)

        # Foydalanuvchi 50% promokodni faollashtiradi
        res = db.redeem_promo_code(801, "super50")
        self.assertTrue(res["ok"])
        self.assertEqual(res["discount_percent"], 50)
        disc = db.get_active_discount(801)
        self.assertIsNotNone(disc)
        self.assertEqual(disc["percent"], 50)

        # Chek tasdiqlanganda chegirma ishlatilgan deb belgilanadi
        req_id = db.create_payment_request(801, "file_1", tier=1, days=30, amount=7500, discount_code="SUPER50", discount_percent=50)
        approved = db.approve_payment_request(req_id)
        self.assertEqual(approved["amount"], 7500)
        self.assertEqual(approved["discount_percent"], 50)
        self.assertIsNone(db.get_active_discount(801))

        # Token bilan sotib olishda ham chegirma qo'llaniladi va iste'mol qilinadi
        db.create_promo_code("save70", max_uses=1, discount_percent=70)
        db.redeem_promo_code(802, "SAVE70")
        db.add_tokens(802, 30, "seed")
        cost = db.calc_discounted_price(config.PREMIUM_PLANS[30]["tokens"], 70, minimum=1)
        tx = db.spend_tokens_for_premium(802, cost, 30, 1, consume_discount=True)
        self.assertIsNotNone(tx)
        self.assertEqual(tx["balance"], 30 - cost)
        self.assertIsNone(db.get_active_discount(802))

    def test_dynamic_announce_channels_crud_and_no_hardcoded_default(self):
        self.assertEqual(config.ANNOUNCE_CHANNEL, "")
        self.assertEqual(db.list_announce_channels(), [])

        id1 = db.add_announce_channel(-100111222, "kanal1", "Kino 1", "https://t.me/kanal1")
        id2 = db.add_announce_channel(-100333444, None, "Yopiq Kino 2", None)
        chs = db.list_announce_channels()
        self.assertEqual(len(chs), 2)
        self.assertEqual(db.get_announce_channel(id1)["title"], "Kino 1")
        self.assertTrue(db.delete_announce_channel(id2))
        self.assertEqual(len(db.list_announce_channels()), 1)

    def test_auto_movie_footer_no_duplicate_and_metadata_safe(self):
        raw = "🎬 <b>Interstellar</b>\n📅 Yili: 2014\n🎭 Janri: Fantastika"
        with_footer = append_movie_footer(raw, "1050", "uzfilm_bot")
        self.assertIn("🔢 Kino kodi: <code>1050</code>", with_footer)
        self.assertIn("🤖 Bot: @uzfilm_bot", with_footer)
        self.assertTrue(with_footer.endswith("@uzfilm_bot"))

        # Qayta chaqirilsa takrorlanmaydi
        again = append_movie_footer(with_footer, "1050", "@uzfilm_bot")
        self.assertEqual(again.count("1050"), 1)
        self.assertEqual(again.count("@uzfilm_bot"), 1)

        meta = parse_info_metadata(with_footer, "1050")
        self.assertEqual(meta["title"], "Interstellar")
        self.assertEqual(meta["year"], 2014)

        # Juda uzun HTML matn qisqartirilganda teglar buzilmasligi kerak
        long_html = "<b>" + ("A" * 1100) + "</b>"
        safe = append_movie_footer(long_html, "1050", "uzfilm_bot", max_len=1024)
        self.assertLessEqual(len(safe), 1024)
        self.assertIn("</b>", safe)
        self.assertTrue(safe.endswith("@uzfilm_bot"))

    def test_share_button_uses_inline_query_for_full_post(self):
        movie = {"code": "1050", "title": "Interstellar", "hd_video_file_id": None}
        mkb = movie_keyboard(movie, user_id=None, bot_username="uzfilm_bot")
        share_btns = [
            b for row in mkb.inline_keyboard for b in row
            if b.text == "📤 Ulashish"
        ]
        self.assertEqual(len(share_btns), 1)
        self.assertEqual(share_btns[0].switch_inline_query, "share_1050")
        self.assertIsNone(share_btns[0].url)

        skb = seasons_keyboard("2050", 2, user_id=None, bot_username="uzfilm_bot", title="Dark")
        s_share = [
            b for row in skb.inline_keyboard for b in row
            if b.text == "📤 Ulashish"
        ]
        self.assertEqual(len(s_share), 1)
        self.assertEqual(s_share[0].switch_inline_query, "share_2050")


if __name__ == "__main__":
    unittest.main()
