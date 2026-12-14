"""6-bosqich (Telegram Mini App auth, REST API, Katalog, O'yinlar, Premium, Pasport) testlari."""

import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from urllib.parse import urlencode
from aiohttp.test_utils import AioHTTPTestCase

import config
import db
from webapp.auth import verify_telegram_init_data
from webapp.server import create_webapp


def _build_init_data(bot_token: str, user_obj: dict, auth_date: int | None = None) -> str:
    auth_date = int(auth_date or time.time())
    pairs = {
        "auth_date": str(auth_date),
        "query_id": "AAEAAAE",
        "user": json.dumps(user_obj, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(pairs)


class MiniAppAuthTests(unittest.TestCase):
    def test_verify_init_data_valid_tampered_and_expired(self):
        token = "123456:TEST_BOT_TOKEN"
        raw = _build_init_data(token, {"id": 999, "first_name": "Ali"})
        parsed = verify_telegram_init_data(raw, token)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["user_id"], 999)

        # Imzo buzilsa None
        self.assertIsNone(verify_telegram_init_data(raw + "x", token))

        # Eskirgan auth_date rad etiladi
        old_raw = _build_init_data(token, {"id": 999}, auth_date=int(time.time()) - 200000)
        self.assertIsNone(verify_telegram_init_data(old_raw, token, max_age_seconds=86400))


class MiniAppApiTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_webapp.db")
        self._old_db = db.DB_NAME
        self._old_token = config.BOT_TOKEN
        db.DB_NAME = self.db_path
        config.BOT_TOKEN = "123456:TEST_BOT_TOKEN"
        db.init_db()
        db.add_movie("101", "", "v1", "🎬 Avatar\n📅 Yili: 2009\n🎭 Janri: Fantastika\n⭐ IMDb: 7.9")
        return create_webapp(bot_username="uzfilm_test_bot", demo_user_id=0)

    async def tearDownAsync(self):
        config.BOT_TOKEN = self._old_token
        db.DB_NAME = self._old_db
        self.tmp.cleanup()
        await super().tearDownAsync()

    def _headers(self, uid: int = 505) -> dict:
        raw = _build_init_data("123456:TEST_BOT_TOKEN", {"id": uid, "first_name": "TestUser"})
        return {"X-Telegram-Init-Data": raw}

    async def test_unauthorized_rejected_and_static_loads(self):
        resp_index = await self.client.get("/")
        self.assertEqual(resp_index.status, 200)
        html = await resp_index.text()
        self.assertIn("UZFILM", html)

        resp_unauth = await self.client.get("/api/bootstrap")
        self.assertEqual(resp_unauth.status, 401)

    async def test_catalog_detail_favorite_rate_and_poster(self):
        h = self._headers(505)
        boot = await (await self.client.get("/api/bootstrap", headers=h)).json()
        self.assertEqual(boot["user"]["id"], 505)

        cat = await (await self.client.get("/api/catalog?q=аватар", headers=h)).json()
        self.assertEqual(cat["total"], 1)
        self.assertEqual(cat["items"][0]["code"], "101")

        det = await (await self.client.get("/api/item/movie/101", headers=h)).json()
        self.assertEqual(det["title"], "Avatar")

        poster_resp = await self.client.get("/api/poster/movie/101")
        self.assertEqual(poster_resp.status, 200)
        self.assertIn("svg", poster_resp.content_type)

        fav = await (await self.client.post("/api/favorite", headers=h, json={"kind": "movie", "code": "101"})).json()
        self.assertTrue(fav["is_favorite"])

        rate = await (await self.client.post("/api/rate", headers=h, json={"kind": "movie", "code": "101", "score": 5})).json()
        self.assertEqual(rate["xp_earned"], 5)

        rev = await (await self.client.post("/api/review", headers=h, json={
            "kind": "movie", "code": "101", "review": "Ajoyib film!"
        })).json()
        self.assertTrue(rev["ok"])
        self.assertEqual(rev["reviews"][0]["review"], "Ajoyib film!")

        mood = await (await self.client.get("/api/mood?mood=adrenaline", headers=h)).json()
        self.assertEqual(len(mood["items"]), 1)

        sub = await (await self.client.post("/api/check_subscription", headers=h)).json()
        self.assertTrue(sub["ok"])

    async def test_games_promo_and_token_purchase(self):
        h = self._headers(606)
        qid = db.add_quiz_question("Avatar qaysi janrda?", ["Fantastika", "Komediya"], 0, movie_code="101")
        gs = await (await self.client.get("/api/games/state", headers=h)).json()
        self.assertIsNotNone(gs["emoji_puzzle"])
        self.assertIsNotNone(gs["photo_quiz"])
        self.assertIsNotNone(gs["battle"])

        qz = await (await self.client.post("/api/games/quiz", headers=h, json={"question_id": qid, "selected_index": 0})).json()
        self.assertTrue(qz["ok"])
        self.assertTrue(qz["is_correct"])

        qimg = await self.client.get(f"/api/quiz_photo/{qid}")
        self.assertEqual(qimg.status, 200)

        # Kino Battle ovoz
        bv = await (await self.client.post("/api/games/battle", headers=h, json={"battle_id": gs["battle"]["id"], "choice": "a"})).json()
        self.assertTrue(bv["ok"])

        # Sirli Quti
        bx = await (await self.client.post("/api/games/box", headers=h)).json()
        self.assertTrue(bx["ok"])

        # Promokod orqali 5 token va token bilan 1 kunlik sinov sotib olish (alohida user bilan, qutidan VIP chiqishi mumkin)
        h_buy = self._headers(607)
        db.create_promo_code("APP5", days=0, tokens=5, max_uses=5)
        pr = await (await self.client.post("/api/promo", headers=h_buy, json={"code": "APP5"})).json()
        self.assertTrue(pr["ok"])

        buy = await (await self.client.post("/api/premium/buy_tokens", headers=h_buy, json={"days": 1})).json()
        self.assertTrue(buy["ok"])
        self.assertTrue(db.is_premium_active(607))

        png_resp = await self.client.get("/api/passport.png", headers=h)
        self.assertEqual(png_resp.status, 200)
        png_bytes = await png_resp.read()
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == "__main__":
    unittest.main()
