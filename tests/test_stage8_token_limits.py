"""Token ekonomiyasi, cheksiz token yig'ishga qarshi limitlar va Premium narxlari testlari."""

import os
import tempfile
import unittest

import config
import db


class TokenLimitsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_token_limits.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_premium_token_prices_raised(self):
        self.assertEqual(config.TRIAL_DAY_TOKEN_COST, 10)
        self.assertEqual(config.PREMIUM_PLANS[7]["tokens"], 25)
        self.assertEqual(config.PREMIUM_PLANS[15]["tokens"], 45)
        self.assertEqual(config.PREMIUM_PLANS[30]["tokens"], 75)
        self.assertEqual(config.DAILY_GAME_TOKEN_CAP, 5)
        self.assertEqual(config.GROUP_DAILY_TOKEN_LIMIT, 2)
        self.assertEqual(config.DUEL_DAILY_TOKEN_LIMIT, 2)
        self.assertEqual(config.DUEL_DRAW_TOKENS, 0)
        self.assertEqual(config.PREMIUM_TOKEN_MULTIPLIER, 1)

    def test_group_game_daily_token_limit_and_cooldown(self):
        chat_id = -100777111
        uid = 1001
        self.assertEqual(db.get_group_cooldown_left(chat_id, 20), 0)

        # 1-chi to'g'ri javob -> +1 token
        q1 = db.start_group_question(chat_id)
        self.assertGreater(db.get_group_cooldown_left(chat_id, 20), 0)
        r1 = db.answer_group_question(
            chat_id, uid, "Ali", q1["correct_index"],
            reward_tokens=1, daily_source_limit=2, daily_token_cap=5,
        )
        self.assertEqual(r1["tokens_earned"], 1)

        # 2-chi to'g'ri javob -> +1 token
        q2 = db.start_group_question(chat_id)
        r2 = db.answer_group_question(
            chat_id, uid, "Ali", q2["correct_index"],
            reward_tokens=1, daily_source_limit=2, daily_token_cap=5,
        )
        self.assertEqual(r2["tokens_earned"], 1)

        # 3-chi to'g'ri javob (boshqa guruhda ham!) -> 0 token, lekin o'yin va XP ishlaydi
        q3 = db.start_group_question(-100888222)
        r3 = db.answer_group_question(
            -100888222, uid, "Ali", q3["correct_index"],
            reward_tokens=1, daily_source_limit=2, daily_token_cap=5,
        )
        self.assertEqual(r3["status"], "won")
        self.assertEqual(r3["tokens_earned"], 0)
        self.assertTrue(r3["token_cap_reached"])
        self.assertEqual(db.get_tokens(uid), 2)

    def test_duel_daily_limit_and_no_draw_farming(self):
        u1, u2 = 2001, 2002

        def _play_duel(win_for_u1: bool, draw: bool = False):
            d = db.create_duel(u1, count=1)
            code = d["code"]
            db.join_duel(code, u2)
            cur = db.get_duel(code)
            q1 = db.get_duel_question(cur, u1)
            q2 = db.get_duel_question(cur, u2)
            ans1 = q1["correct_index"] if (win_for_u1 or draw) else (q1["correct_index"] + 1) % len(q1["options"])
            ans2 = q2["correct_index"] if draw else (q2["correct_index"] + 1) % len(q2["options"])
            db.submit_duel_answer(
                code, u1, ans1, win_tokens=2, draw_tokens=0,
                daily_source_limit=2, daily_token_cap=5,
            )
            return db.submit_duel_answer(
                code, u2, ans2, win_tokens=2, draw_tokens=0,
                daily_source_limit=2, daily_token_cap=5,
            )

        # 1-duel g'alaba -> u1 +2 token
        res1 = _play_duel(win_for_u1=True)
        self.assertEqual(res1["creator_tokens"], 2)
        # 2-duel g'alaba -> limit to'lgan, 0 token
        res2 = _play_duel(win_for_u1=True)
        self.assertEqual(res2["creator_tokens"], 0)
        # Durang -> 0 token (ikkala hisobdan ham token yig'ib bo'lmaydi)
        res3 = _play_duel(win_for_u1=False, draw=True)
        self.assertEqual(res3["creator_tokens"], 0)
        self.assertEqual(res3["opponent_tokens"], 0)
        self.assertEqual(db.get_tokens(u1), 2)
        self.assertEqual(db.get_tokens(u2), 0)

    def test_global_daily_game_token_cap_across_all_games(self):
        uid = 3001
        # Viktorina + Emoji + Sirli Quti + Guruh + Duel hammasi bitta 5 token limitga bo'ysunadi
        for _ in range(3):
            q = db.get_next_quiz_for_user(uid)
            db.submit_quiz_answer(uid, q["id"], q["correct_index"], reward_tokens=1, daily_token_cap=5)
        self.assertEqual(db.get_tokens(uid), 3)

        # 2 ta emoji -> jami 5 (capga yetdi)
        for _ in range(2):
            p = db.get_next_emoji_puzzle(uid)
            db.submit_emoji_answer(uid, p["id"], p["correct_index"], reward_tokens=1, daily_token_cap=5)
        self.assertEqual(db.get_tokens(uid), 5)

        # 3-emoji -> 0 token, faqat XP
        p3 = db.get_next_emoji_puzzle(uid)
        r3 = db.submit_emoji_answer(uid, p3["id"], p3["correct_index"], reward_tokens=1, daily_token_cap=5)
        self.assertEqual(r3["tokens_earned"], 0)
        self.assertTrue(r3["token_cap_reached"])

        # Guruh o'yini ham 0 token
        gq = db.start_group_question(-100555)
        gr = db.answer_group_question(
            -100555, uid, "Grinder", gq["correct_index"],
            reward_tokens=1, daily_source_limit=2, daily_token_cap=5,
        )
        self.assertEqual(gr["tokens_earned"], 0)

        # Sirli Quti jackpot ham cap to'lganda XPga aylanadi
        class FixedRng:
            def random(self):
                return 0.20

        box = db.open_lucky_box(uid, premium_tier=0, box_limit=1, rng=FixedRng(), daily_token_cap=5)
        self.assertEqual(box["tokens_won"], 0)
        self.assertEqual(box["prize_type"], "xp")
        self.assertEqual(db.get_tokens(uid), 5)


if __name__ == "__main__":
    unittest.main()
