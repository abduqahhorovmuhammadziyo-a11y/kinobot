"""TMDB o'zbek tiliga avtomatik tarjima (Gemini + Google Translate zaxira) va davlat lug'ati testlari."""

import json
import unittest
from unittest.mock import patch

from services.tmdb import build_tmdb_caption, parse_tmdb_details
from services.translator import (
    _extract_gemini_text,
    build_gemini_translation_payload,
    is_probably_uzbek,
    translate_country_name,
    translate_movie_text_to_uz,
)


class UzTranslatorTests(unittest.TestCase):
    def test_country_translation_map(self):
        self.assertEqual(translate_country_name({"iso_3166_1": "US", "name": "United States of America"}), "AQSH")
        self.assertEqual(translate_country_name({"iso_3166_1": "GB", "name": "United Kingdom"}), "Buyuk Britaniya")
        self.assertEqual(translate_country_name({"iso_3166_1": "KR", "name": "South Korea"}), "Janubiy Koreya")
        self.assertEqual(translate_country_name({"iso_3166_1": "TR", "name": "Turkey"}), "Turkiya")
        self.assertEqual(translate_country_name({"iso_3166_1": "UZ", "name": "Uzbekistan"}), "O'zbekiston")
        self.assertEqual(translate_country_name({"iso_3166_1": "ZZ", "name": "Customland"}), "Customland")

    def test_is_probably_uzbek(self):
        self.assertTrue(is_probably_uzbek("Bu film oila va do'stlik haqida ajoyib hikoya."))
        self.assertFalse(is_probably_uzbek("Этот фильм рассказывает о семье и дружбе."))
        self.assertFalse(is_probably_uzbek("A team of explorers travel through a wormhole."))
        self.assertFalse(is_probably_uzbek(""))

    def test_gemini_payload_and_response_extraction(self):
        payload = build_gemini_translation_payload("Inception", "A dream heist.", model="gemini-3.5-flash-lite")
        self.assertEqual(payload["model"], "gemini-3.5-flash-lite")
        self.assertFalse(payload["store"])
        self.assertEqual(payload["response_format"]["type"], "text")
        self.assertEqual(payload["response_format"]["mime_type"], "application/json")
        self.assertIn("title", payload["response_format"]["schema"]["properties"])

        fake_resp = {
            "steps": [
                {"type": "thought", "summary": "..."},
                {
                    "type": "model_output",
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps({"title": "Muqaddima", "overview": "Tush ichidagi tush haqida."}, ensure_ascii=False),
                        }
                    ],
                },
            ]
        }
        extracted = _extract_gemini_text(fake_resp)
        data = json.loads(extracted)
        self.assertEqual(data["title"], "Muqaddima")

    def test_skip_translation_when_already_uzbek(self):
        with patch("services.translator.translate_with_gemini") as mock_gem, \
             patch("services.translator.translate_with_google") as mock_gt:
            res = translate_movie_text_to_uz(
                "O'rgimchak odam",
                "Yangi qahramon haqida.",
                has_uz_title=True,
                has_uz_overview=True,
                gemini_api_key="test-key",
            )
            self.assertEqual(res["provider"], "uz_native")
            mock_gem.assert_not_called()
            mock_gt.assert_not_called()

    def test_gemini_primary_then_google_fallback(self):
        # 1) Gemini ishlasa -> provider == "gemini"
        with patch(
            "services.translator.translate_with_gemini",
            return_value={"title": "Yulduzlararo", "overview": "Koinot safari haqida."},
        ), patch("services.translator.translate_with_google") as mock_gt:
            res = translate_movie_text_to_uz(
                "Interstellar", "A team travels through a wormhole.",
                source_lang="en-US", gemini_api_key="test-key",
            )
            self.assertEqual(res["provider"], "gemini")
            self.assertEqual(res["title"], "Yulduzlararo")
            mock_gt.assert_not_called()

        # 2) Gemini xato bersa (None) -> avtomatik Google Translate zaxirasi ishlaydi
        with patch("services.translator.translate_with_gemini", return_value=None), \
             patch("services.translator.translate_with_google", side_effect=["Интерстеллар UZ", "Koinot haqida."]) as mock_gt:
            res2 = translate_movie_text_to_uz(
                "Интерстеллар", "О путешествии в космос.",
                source_lang="ru-RU", gemini_api_key="test-key",
            )
            self.assertEqual(res2["provider"], "google")
            self.assertEqual(res2["overview"], "Koinot haqida.")
            self.assertEqual(mock_gt.call_count, 2)

        # 3) GEMINI_API_KEY bo'sh bo'lsa -> to'g'ridan-to'g'ri Google Translate
        with patch("services.translator.translate_with_google", side_effect=["Qora ritsar", "Betmen haqida."]):
            res3 = translate_movie_text_to_uz(
                "Темный рыцарь", "Фильм о Бэтмене.",
                source_lang="ru-RU", gemini_api_key="",
            )
            self.assertEqual(res3["provider"], "google")
            self.assertEqual(res3["title"], "Qora ritsar")

    def test_tmdb_parse_uz_country_and_default_language(self):
        payload = {
            "id": 27205,
            "title": "Muqaddima",
            "original_title": "Inception",
            "release_date": "2010-07-16",
            "genres": [{"name": "Action"}, {"name": "Science Fiction"}],
            "production_countries": [
                {"iso_3166_1": "US", "name": "United States of America"},
                {"iso_3166_1": "GB", "name": "United Kingdom"},
            ],
            "original_language": "en",
            "vote_average": 8.4,
            "runtime": 148,
            "overview": "Tush ichidagi tush haqida.",
        }
        parsed = parse_tmdb_details(payload, kind="movie", default_language="O'zbekcha")
        self.assertEqual(parsed["country"], "AQSH, Buyuk Britaniya")
        self.assertEqual(parsed["language"], "O'zbekcha")
        self.assertEqual(parsed["original_language"], "Inglizcha")
        self.assertIn("AQSH, Buyuk Britaniya", parsed["info"])
        self.assertIn("O&#x27;zbekcha", parsed["info"])

        # build_tmdb_caption xavfsiz uzunlikni saqlaydi
        cap = build_tmdb_caption(
            title="Yangi nom",
            year=2025,
            genres="Jangari",
            country="AQSH",
            language="O'zbekcha",
            overview="A " * 400,
            kind="movie",
        )
        self.assertLessEqual(len(cap), 1024)
        self.assertIn("Yangi nom", cap)


if __name__ == "__main__":
    unittest.main()
