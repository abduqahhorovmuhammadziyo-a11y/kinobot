"""4-bosqich (Yagona Premium, 7/15/30 kun paketlar, Stars, Promokod, Do'stga sovg'a) testlari."""

import os
import sqlite3
import tempfile
import unittest

import config
import db


class Stage4Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage4.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_plans_and_payment_request_days(self):
        self.assertEqual(config.PREMIUM_PLANS[30]["price"], 15000)
        self.assertEqual(sorted(config.PREMIUM_PLANS.keys()), [7, 15, 30])
        self.assertEqual(config.CONTENT_LEVEL_NAMES, {0: "🆓 Oddiy", 1: "💎 Premium"})

        req_15 = db.create_payment_request(101, "file_abc", tier=1, days=15)
        res = db.approve_payment_request(req_15, default_days=30)
        self.assertIsNotNone(res)
        self.assertEqual(res["days"], 15)
        self.assertTrue(db.is_premium_active(101))
        # Qayta tasdiqlash bloklanadi
        self.assertIsNone(db.approve_payment_request(req_15, default_days=30))

    def test_stars_payment_idempotency(self):
        first = db.record_stars_payment("chg_001", 201, 35, 7)
        self.assertIsNotNone(first)
        self.assertEqual(first["days"], 7)
        self.assertTrue(db.is_premium_active(201))

        # Bir xil charge_id ikkinchi marta hisoblanmasligi kerak
        dup = db.record_stars_payment("chg_001", 201, 35, 7)
        self.assertIsNone(dup)

        cnt, total = db.get_payments_summary()
        self.assertEqual((cnt, total), (1, 35))

    def test_promo_codes_lifecycle(self):
        saved = db.create_promo_code("vip7", days=7, tokens=3, max_uses=1)
        self.assertEqual(saved, "VIP7")

        ok = db.redeem_promo_code(301, "vip7")
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["days"], 7)
        self.assertEqual(ok["tokens"], 3)
        self.assertTrue(db.is_premium_active(301))
        self.assertEqual(db.get_tokens(301), 3)

        # O'sha user qayta ishlata olmaydi
        again = db.redeem_promo_code(301, "VIP7")
        self.assertFalse(again["ok"])

        # Limit tugaganidan keyin boshqa user ham ishlata olmaydi
        exhausted = db.redeem_promo_code(302, "VIP7")
        self.assertFalse(exhausted["ok"])
        self.assertEqual(exhausted["reason"], "exhausted")

        self.assertTrue(db.delete_promo_code("VIP7"))
        self.assertEqual(db.list_promo_codes(), [])

    def test_gift_tokens_as_premium(self):
        db.add_tokens(401, 10, "test_seed")
        # O'ziga sovg'a rad etiladi
        self_res = db.gift_tokens_as_premium(401, 401, 5, 7)
        self.assertFalse(self_res["ok"])
        self.assertEqual(self_res["reason"], "self")

        # Do'stiga 7 kunlik sovg'a (5 token)
        gift_res = db.gift_tokens_as_premium(401, 402, 5, 7)
        self.assertTrue(gift_res["ok"])
        self.assertEqual(gift_res["balance"], 5)
        self.assertTrue(db.is_premium_active(402))

        # Yetarli token bo'lmasa rad etiladi
        low_res = db.gift_tokens_as_premium(401, 403, 9, 15)
        self.assertFalse(low_res["ok"])
        self.assertEqual(low_res["reason"], "insufficient")

    def test_legacy_level2_content_normalized_to_1(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "INSERT INTO movies (code, video_file_id, info, is_premium, premium_level) "
            "VALUES ('999', 'vid_999', '🎬 VIP Film', 1, 2)"
        )
        conn.commit()
        conn.close()

        db.init_db()
        movie = db.get_movie("999")
        self.assertEqual(movie["premium_level"], 1)

    def test_premium_router_imports_cleanly(self):
        import handlers.premium
        self.assertEqual(handlers.premium.BTN_PROMO_ADMIN, "🎟 Promokodlar")

    def test_sponsor_join_request_lifecycle(self):
        sp_id = db.add_sponsor(-100999888, None, "Yopiq Homiy", "https://t.me/+secret", target=1)
        self.assertIsNotNone(db.find_active_sponsor_by_chat(-100999888))
        self.assertFalse(db.has_sponsor_join_request(sp_id, 777))
        db.record_sponsor_join_request(sp_id, 777)
        self.assertTrue(db.has_sponsor_join_request(sp_id, 777))
        # Birinchi ko'rishda not_member, ariza bilan kirganda is_member=True bo'lganda maqsadga yetadi
        self.assertIsNone(db.record_sponsor_seen(sp_id, 777, False))
        done = db.record_sponsor_seen(sp_id, 777, True)
        self.assertIsNotNone(done)
        self.assertTrue(done["finished"])
        self.assertIsNone(db.find_active_sponsor_by_chat(-100999888))


if __name__ == "__main__":
    unittest.main()
