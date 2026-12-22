"""12-bosqich: UZFILM AI-Rejim (matn, rasm/kadr, ovoz, tahlil, viral post, kunlik limit) testlari."""

import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import config
import db
from handlers import ai_mode
from keyboards.modern import dashboard_keyboard, movie_keyboard, seasons_keyboard
from services import ai_assistant as ai
from services.hooks import hooks


def _run_coro(coro):
    try:
        while True:
            coro.send(None)
    except StopIteration as stop:
        return stop.value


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


class Stage12AiModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage12.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()
        ai_mode._ANALYSIS_CACHE.clear()
        ai_mode._AI_POST_CACHE.clear()
        self._old_bot_username = hooks.bot_username
        hooks.bot_username = "uzfilm_bot"

    def tearDown(self):
        db.DB_NAME = self._old_db
        hooks.bot_username = self._old_bot_username
        ai_mode._ANALYSIS_CACHE.clear()
        ai_mode._AI_POST_CACHE.clear()
        self.tmp.cleanup()

    def test_catalog_snapshot_and_prompt_formatter(self):
        db.add_movie("1001", "p1", "v1", "🎬 <b>Interstellar</b>\n📅 Yili: 2014\n🎭 Janri: Fantastika")
        db.add_series("2001", "p2", "📺 <b>Dark</b>\n📅 Yili: 2017\n🎭 Janri: Triller", 3, premium_level=1)
        snap = db.get_catalog_snapshot(limit=50)
        self.assertEqual(len(snap), 2)
        text = ai.format_catalog_for_prompt(snap)
        self.assertIn("[1001] Interstellar", text)
        self.assertIn("[2001] Dark", text)
        self.assertIn("PREMIUM", text)

    def test_recommend_filters_hallucinated_codes(self):
        catalog = [
            {"kind": "movie", "code": "1001", "title": "Interstellar", "year": 2014, "genres": "Fantastika", "premium_level": 0, "summary": "Koinot"},
            {"kind": "movie", "code": "1002", "title": "Inception", "year": 2010, "genres": "Fantastika", "premium_level": 0, "summary": "Tush"},
        ]
        fake = _gemini_resp({
            "reply": "Sizga mana bu kinolar juda mos keladi!",
            "detected_titles": ["Inception", "Muqaddima"],
            "recommendations": [
                {"code": "1001", "reason": "Miyani ishlatadigan fantastika."},
                {"code": "9999", "reason": "Bazada yo'q kod — filtrlanishi kerak!"},
                {"code": "1002", "reason": "Tush ichidagi tush."},
            ],
            "suggest_order": False,
        })
        with patch("services.ai_assistant._http_post_json", return_value=fake):
            res = ai.recommend_from_query("miyaga yoqadigan fantastika", catalog, api_key="test-key")
        self.assertIsNotNone(res)
        self.assertEqual([r["code"] for r in res["recommendations"]], ["1001", "1002"])
        self.assertEqual(res["detected_titles"], ["Inception", "Muqaddima"])

    def test_multimodal_image_and_voice_payloads(self):
        captured = []

        def fake_post(url, payload, headers, timeout=25):
            captured.append(payload)
            if any(b.get("type") == "image" for b in (payload["input"] if isinstance(payload["input"], list) else [])):
                return _gemini_resp({
                    "found": True,
                    "title_uz": "Yulduzlararo",
                    "title_en": "Interstellar",
                    "year": 2014,
                    "confidence": "yuqori",
                    "summary": "Koinot kemasi va qora tuynuk sahnasi.",
                })
            return _gemini_resp({
                "transcript": "Menga kulgili kino ber",
                "reply": "Mana zo'r komediya!",
                "detected_titles": [],
                "recommendations": [{"code": "1001", "reason": "Juda qiziqarli."}],
                "suggest_order": False,
            })

        with patch("services.ai_assistant._http_post_json", side_effect=fake_post):
            img_res = ai.identify_movie_from_image(b"jpegdata", mime_type="image/jpeg", api_key="test-key")
            voice_res = ai.recommend_from_voice(
                b"oggdata",
                [{"kind": "movie", "code": "1001", "title": "Home Alone", "genres": "Komediya"}],
                mime_type="audio/ogg",
                api_key="test-key",
            )

        self.assertTrue(img_res["found"])
        self.assertEqual(img_res["title_en"], "Interstellar")
        self.assertEqual(img_res["year"], 2014)
        self.assertEqual(captured[0]["input"][1]["type"], "image")
        self.assertEqual(captured[0]["input"][1]["mime_type"], "image/jpeg")

        self.assertEqual(voice_res["transcript"], "Menga kulgili kino ber")
        self.assertEqual(voice_res["recommendations"][0]["code"], "1001")
        self.assertEqual(captured[1]["input"][1]["type"], "audio")
        self.assertEqual(captured[1]["input"][1]["mime_type"], "audio/ogg")

    def test_spoiler_free_analysis_and_viral_post(self):
        item = {"title": "Interstellar", "year": 2014, "genres": "Fantastika", "rating_imdb": 8.4, "info": "Koinot safari"}
        fake_analysis = _gemini_resp({
            "why_watch": "Ajoyib syujet va musiqa.",
            "best_for": "Ilmiy fantastika muxlislariga.",
            "mood": "Hayajonli va ta'sirli",
            "family_note": "Oila bilan ko'rishga mos.",
        })
        fake_post = _gemini_resp({
            "post_text": "Bu kino sizni hayratga soladi!\nKino kodi: 1001\n@uzfilm_bot",
            "reels_script": "Hook: Bu film oxirida yig'latadi...",
            "hashtags": "#kino #interstellar #fantastika",
        })
        with patch("services.ai_assistant._http_post_json", side_effect=[fake_analysis, fake_post]):
            a = ai.analyze_movie_spoiler_free(item, api_key="test-key")
            p = ai.generate_viral_post(item, "1001", bot_username="uzfilm_bot", api_key="test-key")
        html = ai.format_analysis_html("Interstellar", a)
        self.assertIn("Nega ko'rish kerak", html)
        self.assertIn("Kino kodi: 1001", p["post_text"])
        self.assertIn("#kino", p["hashtags"])

    def test_daily_quota_free_vs_premium_vs_admin_and_keyboards(self):
        free_uid = 501
        prem_uid = 502
        admin_uid = 503
        db.grant_premium(prem_uid, 30, tier=1)

        with patch.object(ai_mode, "ADMIN_IDS", [admin_uid]), \
             patch.object(ai_mode, "FREE_DAILY_AI_LIMIT", 2), \
             patch.object(ai_mode, "PREMIUM_DAILY_AI_LIMIT", 5):
            # Free limit = 2
            self.assertTrue(ai_mode._has_ai_quota(free_uid)[0])
            ai_mode._consume_ai_quota(free_uid)
            ai_mode._consume_ai_quota(free_uid)
            self.assertFalse(ai_mode._has_ai_quota(free_uid)[0])

            # Premium limit = 5
            self.assertEqual(ai_mode._ai_limit_for_user(prem_uid), (5, True))
            self.assertTrue(ai_mode._has_ai_quota(prem_uid)[0])

            # Admin unlimited
            self.assertEqual(ai_mode._ai_limit_for_user(admin_uid), (None, True))
            self.assertTrue(ai_mode._has_ai_quota(admin_uid)[0])

        # Keyboards include AI buttons
        dkb = dashboard_keyboard()
        d_texts = [b.text for row in dkb.inline_keyboard for b in row]
        self.assertTrue(any("AI Rejim" in t for t in d_texts))

        mkb = movie_keyboard({"code": "1001", "title": "Test", "hd_video_file_id": None}, bot_username="uzfilm_bot")
        m_cbs = [b.callback_data for row in mkb.inline_keyboard for b in row]
        self.assertIn("ai_info:movie:1001", m_cbs)

        skb = seasons_keyboard("2001", 2, bot_username="uzfilm_bot", title="Dark")
        s_cbs = [b.callback_data for row in skb.inline_keyboard for b in row]
        self.assertIn("ai_info:series:2001", s_cbs)

    def test_cached_analysis_callback_skips_second_api_call(self):
        async def run():
            db.add_movie("1001", "p1", "v1", "🎬 <b>Interstellar</b>\n📅 Yili: 2014")
            cb = MagicMock()
            cb.from_user.id = 601
            cb.data = "ai_info:movie:1001"
            cb.answer = AsyncMock()
            cb.message.answer = AsyncMock()

            fake_a = {
                "why_watch": "Zo'r film.",
                "best_for": "Hamma uchun.",
                "mood": "Hayajonli",
                "family_note": "Mos.",
            }
            with patch.object(ai_mode, "is_ai_configured", return_value=True), \
                 patch.object(ai_mode, "analyze_movie_spoiler_free", return_value=fake_a) as mock_fn, \
                 patch.object(ai_mode, "asyncio") as mock_aio:
                async def fake_to_thread(fn, *args, **kwargs):
                    return fn(*args, **kwargs)
                mock_aio.to_thread = AsyncMock(side_effect=fake_to_thread)

                await ai_mode.ai_movie_analysis_callback(cb)
                await ai_mode.ai_movie_analysis_callback(cb)
                self.assertEqual(mock_fn.call_count, 1)
                self.assertEqual(cb.message.answer.await_count, 2)

        _run_coro(run())


if __name__ == "__main__":
    unittest.main()
