"""3-bosqich (O'yinlar Markazi, XP unvonlar, Emoji, Sirli Quti, 1v1 Duel, Guruh o'yini) testlari."""

import os
import random
import tempfile
import unittest

import db
from services.ui import profile_text


class Stage3Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage3.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_xp_ranks_and_profile_text(self):
        self.assertEqual(db.get_rank_info(0)["title"], "Yangi tomoshabin")
        self.assertEqual(db.get_rank_info(50)["title"], "Kinoman")
        self.assertEqual(db.get_rank_info(1000)["title"], "Oskar Egasi")

        db.add_xp(101, 60, win_delta=2, duel_delta=1)
        gp = db.get_user_game_profile(101)
        self.assertEqual(gp["xp"], 60)
        self.assertEqual(gp["wins"], 2)
        self.assertEqual(gp["title"], "Kinoman")

        txt = profile_text(101, "Ali")
        self.assertIn("Kinoman", txt)
        self.assertIn("60/200 XP", txt)

    def test_daily_energy_limit_and_emoji_puzzle(self):
        for i in range(5):
            ok, used = db.consume_daily_limit(201, "quiz", 5)
            self.assertTrue(ok)
            self.assertEqual(used, i + 1)
        ok, used = db.consume_daily_limit(201, "quiz", 5)
        self.assertFalse(ok)
        self.assertEqual(used, 5)

        puzzle = db.get_next_emoji_puzzle(201)
        self.assertIsNotNone(puzzle)
        res = db.submit_emoji_answer(201, puzzle["id"], puzzle["correct_index"], reward_tokens=2, xp_reward=15)
        self.assertTrue(res["is_correct"])
        self.assertEqual(res["tokens_earned"], 2)
        self.assertEqual(db.get_tokens(201), 2)
        # Takroriy javob bloklanadi
        self.assertIsNone(db.submit_emoji_answer(201, puzzle["id"], puzzle["correct_index"]))

    def test_lucky_box_rewards_and_daily_cap(self):
        class FixedRng:
            def __init__(self, val):
                self.val = val
            def random(self):
                return self.val

        # Free user roll < 0.14 -> 1-day Standart VIP trial
        res = db.open_lucky_box(301, premium_tier=0, box_limit=1, rng=FixedRng(0.05))
        self.assertIsNotNone(res)
        self.assertEqual(res["prize_type"], "vip_trial")
        self.assertEqual(db.get_premium_tier(301), 1)
        # 2nd attempt same day for free user -> blocked
        self.assertIsNone(db.open_lucky_box(301, premium_tier=0, box_limit=1, rng=FixedRng(0.5)))

        # Premium user gets multiple daily boxes and jackpot bonus
        db.grant_premium(302, 30, tier=2)
        r1 = db.open_lucky_box(302, premium_tier=2, box_limit=3, rng=FixedRng(0.20))
        r2 = db.open_lucky_box(302, premium_tier=2, box_limit=3, rng=FixedRng(0.50))
        self.assertEqual(r1["tokens_won"], 5)
        self.assertEqual(r2["tokens_won"], 2)
        self.assertEqual(db.get_tokens(302), 7)

    def test_duel_full_lifecycle(self):
        duel = db.create_duel(401, count=3)
        self.assertIsNotNone(duel)
        code = duel["code"]

        joined = db.join_duel(code, 402)
        self.assertEqual(joined["status"], "active")
        self.assertEqual(joined["opponent_id"], 402)

        # Creator answers all 3 correctly; opponent answers all 3 wrongly
        for _ in range(3):
            cur_duel = db.get_duel(code)
            q1 = db.get_duel_question(cur_duel, 401)
            db.submit_duel_answer(code, 401, q1["correct_index"], win_tokens=3, xp_win=40)

            cur_duel = db.get_duel(code)
            q2 = db.get_duel_question(cur_duel, 402)
            wrong_idx = (q2["correct_index"] + 1) % len(q2["options"])
            last = db.submit_duel_answer(code, 402, wrong_idx, win_tokens=3, xp_win=40)

        self.assertTrue(last["just_finished"])
        self.assertEqual(last["winner_id"], 401)
        self.assertEqual(db.get_tokens(401), 3)
        self.assertEqual(db.get_tokens(402), 0)

    def test_group_game_first_winner_only(self):
        q = db.start_group_question(-100999)
        self.assertIsNotNone(q)

        wrong = (q["correct_index"] + 1) % len(q["options"])
        r_wrong = db.answer_group_question(-100999, 501, "Hasan", wrong)
        self.assertEqual(r_wrong["status"], "wrong")

        r_win = db.answer_group_question(-100999, 502, "Husan", q["correct_index"], reward_tokens=1)
        self.assertEqual(r_win["status"], "won")
        self.assertEqual(db.get_tokens(502), 1)

        # 2-foydalanuvchi kech qolsa closed qaytadi
        r_late = db.answer_group_question(-100999, 501, "Hasan", q["correct_index"])
        self.assertEqual(r_late["status"], "closed")

        top = db.get_group_leaderboard(-100999)
        self.assertEqual(top[0]["user_id"], 502)
        self.assertEqual(top[0]["score"], 1)

    def test_routers_and_keyboards_import_cleanly(self):
        import handlers.games
        import handlers.quiz
        import handlers.modern
        import keyboards.modern

        kb = keyboards.modern.dashboard_keyboard(None)
        callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row if btn.callback_data]
        self.assertIn("game_hub", callbacks)


if __name__ == "__main__":
    unittest.main()
