"""TMDB kengaytirilgan avto-to'ldirish va qisqa video (treyler) funksiyalari testlari."""

import os
import sqlite3
import tempfile
import unittest

import db
from keyboards.modern import movie_keyboard, seasons_keyboard, trailer_buttons
from services.tmdb import (
    build_tmdb_request,
    extract_best_trailer_url,
    extract_credits_summary,
    extract_meta_dict,
    is_bearer_token,
    normalize_genres,
    parse_tmdb_details,
    parse_tmdb_query,
    validate_trailer_url,
)


class TmdbServiceTests(unittest.TestCase):
    def test_auth_modes_v3_and_v4(self):
        self.assertFalse(is_bearer_token("abcd1234efgh"))
        req_v3 = build_tmdb_request("/search/movie", {"query": "Avatar"}, api_key="abcd1234efgh")
        self.assertIn("api_key=abcd1234efgh", req_v3.full_url)
        self.assertNotIn("Authorization", req_v3.headers)

        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signature"
        self.assertTrue(is_bearer_token(jwt))
        req_v4 = build_tmdb_request("/search/movie", {"query": "Avatar"}, api_key=jwt)
        self.assertNotIn("api_key=", req_v4.full_url)
        self.assertEqual(req_v4.headers.get("Authorization"), f"Bearer {jwt}")

    def test_query_parsing(self):
        self.assertEqual(parse_tmdb_query("19995")["tmdb_id"], 19995)
        self.assertEqual(parse_tmdb_query("tmdb:27205")["tmdb_id"], 27205)

        q_url = parse_tmdb_query("https://www.themoviedb.org/tv/1396-breaking-bad")
        self.assertEqual(q_url["tmdb_id"], 1396)
        self.assertEqual(q_url["kind_hint"], "series")

        q_yr = parse_tmdb_query("Avatar 2009")
        self.assertEqual(q_yr["query"], "Avatar")
        self.assertEqual(q_yr["year"], 2009)

        q_yr_p = parse_tmdb_query("Dune (2021)")
        self.assertEqual(q_yr_p["query"], "Dune")
        self.assertEqual(q_yr_p["year"], 2021)

    def test_genre_normalization_uzbek(self):
        res_en = normalize_genres([
            {"name": "Action"}, {"name": "Science Fiction"}, {"name": "Fantasy"}, {"name": "Horror"},
        ])
        self.assertEqual(res_en, "Jangari, Fantastika, Qo'rqinchli")

        res_ru = normalize_genres([{"name": "боевик"}, {"name": "фантастика"}, {"name": "ужасы"}])
        self.assertEqual(res_ru, "Jangari, Fantastika, Qo'rqinchli")

    def test_trailer_and_credits_extraction(self):
        videos = {
            "results": [
                {"site": "Vimeo", "key": "111", "type": "Trailer", "official": True, "iso_639_1": "en"},
                {"site": "YouTube", "key": "teaser1", "type": "Teaser", "official": True, "iso_639_1": "en"},
                {"site": "YouTube", "key": "trailer_ru", "type": "Trailer", "official": True, "iso_639_1": "ru"},
                {"site": "YouTube", "key": "trailer_en", "type": "Trailer", "official": True, "iso_639_1": "en"},
            ]
        }
        self.assertEqual(extract_best_trailer_url(videos), "https://www.youtube.com/watch?v=trailer_ru")
        self.assertIsNone(extract_best_trailer_url({"results": []}))

        credits = {
            "crew": [{"job": "Producer", "name": "Bob"}, {"job": "Director", "name": "Christopher Nolan"}],
            "cast": [{"name": f"Actor {i}"} for i in range(1, 8)],
        }
        director, cast = extract_credits_summary(credits, kind="movie")
        self.assertEqual(director, "Christopher Nolan")
        self.assertEqual(cast, "Actor 1, Actor 2, Actor 3, Actor 4, Actor 5")

    def test_full_parse_tmdb_details_and_caption_limit(self):
        payload = {
            "id": 157336,
            "title": "Interstellar",
            "original_title": "Interstellar",
            "release_date": "2014-11-05",
            "genres": [{"name": "Adventure"}, {"name": "Drama"}, {"name": "Science Fiction"}],
            "production_countries": [{"name": "United States of America"}],
            "original_language": "en",
            "vote_average": 8.44,
            "runtime": 169,
            "overview": "A " + ("long story " * 120),
            "poster_path": "/interstellar.jpg",
            "backdrop_path": "/interstellar_bg.jpg",
            "videos": {"results": [{"site": "YouTube", "key": "zSWdZVtXT7E", "type": "Trailer", "official": True, "iso_639_1": "en"}]},
            "credits": {
                "crew": [{"job": "Director", "name": "Christopher Nolan"}],
                "cast": [{"name": "Matthew McConaughey"}, {"name": "Anne Hathaway"}],
            },
            "external_ids": {"imdb_id": "tt0816692"},
        }
        parsed = parse_tmdb_details(payload, kind="movie")
        self.assertEqual(parsed["tmdb_id"], 157336)
        self.assertEqual(parsed["imdb_id"], "tt0816692")
        self.assertEqual(parsed["director"], "Christopher Nolan")
        self.assertIn("Matthew McConaughey", parsed["cast_names"])
        self.assertEqual(parsed["trailer_url"], "https://www.youtube.com/watch?v=zSWdZVtXT7E")
        self.assertTrue(parsed["backdrop_url"].endswith("/interstellar_bg.jpg"))
        self.assertLessEqual(len(parsed["info"]), 1024)
        self.assertEqual(parsed["genres"], "Sarguzasht, Drama, Fantastika")

        meta = extract_meta_dict(parsed)
        self.assertEqual(meta["tmdb_id"], 157336)
        self.assertEqual(meta["trailer_url"], parsed["trailer_url"])

    def test_validate_trailer_url(self):
        self.assertEqual(validate_trailer_url("https://youtu.be/abc"), "https://youtu.be/abc")
        self.assertIsNone(validate_trailer_url("not a url"))
        self.assertIsNone(validate_trailer_url("ftp://example.com/v.mp4"))


class TrailerDbAndKeyboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_tmdb_trailer.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()

    def tearDown(self):
        db.DB_NAME = self._old_db
        self.tmp.cleanup()

    def test_migration_adds_tmdb_and_trailer_columns(self):
        legacy_path = os.path.join(self.tmp.name, "legacy_tmdb.db")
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
            VALUES ('500', 'v500', '🎬 Dune\n📅 Yili: 2021');
            """
        )
        conn.commit()
        conn.close()

        db.DB_NAME = legacy_path
        db.init_db()
        movie = db.get_movie("500")
        self.assertIsNotNone(movie)
        self.assertIsNone(movie["trailer_video_file_id"])
        self.assertIsNone(movie["trailer_url"])
        self.assertIsNone(movie["tmdb_id"])

    def test_movie_and_series_trailer_crud_and_apply_tmdb(self):
        db.add_movie(
            "301", "p301", "v301", "🎬 Old Title",
            trailer_video_file_id="tr_vid_301",
            trailer_url="https://www.youtube.com/watch?v=abc",
            meta={"tmdb_id": 100, "director": "Dir One", "cast_names": "Actor A", "imdb_id": "tt0000100"},
        )
        m = db.get_movie("301")
        self.assertEqual(m["trailer_video_file_id"], "tr_vid_301")
        self.assertEqual(m["trailer_url"], "https://www.youtube.com/watch?v=abc")
        self.assertEqual(m["tmdb_id"], 100)
        self.assertEqual(m["director"], "Dir One")

        # apply_tmdb_to_content yuklangan qisqa videoni saqlab qolishi kerak
        ok = db.apply_tmdb_to_content(
            "movie", "301", "🎬 Updated Title\n📅 Yili: 2024",
            meta={"tmdb_id": 200, "genres": "Jangari", "trailer_url": "https://www.youtube.com/watch?v=new"},
            poster_file_id="new_poster",
        )
        self.assertTrue(ok)
        m2 = db.get_movie("301")
        self.assertEqual(m2["poster_file_id"], "new_poster")
        self.assertEqual(m2["trailer_video_file_id"], "tr_vid_301")
        self.assertEqual(m2["trailer_url"], "https://www.youtube.com/watch?v=new")
        self.assertEqual(m2["tmdb_id"], 200)

        db.add_series(
            "401", "p401", "📺 Dark", 3,
            trailer_video_file_id="tr_vid_401",
            trailer_url="https://www.youtube.com/watch?v=dark",
        )
        s = db.get_series("401")
        self.assertEqual(s["trailer_video_file_id"], "tr_vid_401")
        self.assertEqual(s["trailer_url"], "https://www.youtube.com/watch?v=dark")

    def test_keyboards_include_trailer_buttons(self):
        movie = {
            "code": "301",
            "title": "Test",
            "hd_video_file_id": None,
            "trailer_video_file_id": "tv1",
            "trailer_url": "https://www.youtube.com/watch?v=xyz",
        }
        btns = trailer_buttons(movie, "movie")
        self.assertEqual(len(btns), 2)
        self.assertEqual(btns[0].callback_data, "trailer:movie:301")
        self.assertEqual(btns[1].url, "https://www.youtube.com/watch?v=xyz")

        mkb = movie_keyboard(movie, user_id=None, bot_username="uzfilm_test")
        flat_cb = [b.callback_data for row in mkb.inline_keyboard for b in row if b.callback_data]
        self.assertIn("trailer:movie:301", flat_cb)

        series = {"code": "401", "trailer_video_file_id": "tsv1", "trailer_url": None}
        skb = seasons_keyboard("401", 2, user_id=None, bot_username="uzfilm_test", title="Dark", series=series)
        flat_scb = [b.callback_data for row in skb.inline_keyboard for b in row if b.callback_data]
        self.assertIn("trailer:series:401", flat_scb)


if __name__ == "__main__":
    unittest.main()
