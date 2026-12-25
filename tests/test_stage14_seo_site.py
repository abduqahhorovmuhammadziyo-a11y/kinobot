"""14-bosqich: UZFILM 52 ommaviy Google SEO SSR sayti testlari."""

import os
import tempfile
import unittest
from aiohttp.test_utils import AioHTTPTestCase

import config
import db
from webapp import site
from webapp.server import create_webapp


class SeoSiteHelperTests(unittest.TestCase):
    def test_slugify_and_youtube_embed(self):
        self.assertEqual(site.slugify("O'rgimchak odam: Uyga yo'l yo'q"), "orgimchak-odam-uyga-yol-yoq")
        self.assertEqual(site.slugify("Интерстеллар"), "interstellar")
        self.assertEqual(site.item_path("movie", "1051", "Interstellar", 2014), "/kino/1051-interstellar-2014")
        self.assertEqual(site.item_path("series", "2001", "Dark 2017", 2017), "/serial/2001-dark-2017")
        self.assertEqual(
            site.youtube_embed_url("https://www.youtube.com/watch?v=zSWdZVtXT7E"),
            "https://www.youtube-nocookie.com/embed/zSWdZVtXT7E",
        )
        self.assertEqual(
            site.youtube_embed_url("https://youtu.be/dQw4w9WgXcQ"),
            "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        )
        self.assertIsNone(site.youtube_embed_url("https://example.com/not-yt"))


class SeoSiteRouteTests(AioHTTPTestCase):
    async def get_application(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_seo.db")
        self._old_db = db.DB_NAME
        self._old_site_url = config.SITE_URL
        self._old_site_name = config.SITE_NAME
        db.DB_NAME = self.db_path
        config.SITE_URL = "https://uzfilm52.uz"
        config.SITE_NAME = "UZFILM 52"
        db.init_db()
        db.add_movie(
            "1051",
            "",
            "v1",
            "🎬 <b>Interstellar</b>\n📅 Yili: 2014\n🎭 Janri: Fantastika, Drama\n⭐ IMDb: 8.7\n⏱ 169 daq\n\nKoinot safari haqida.",
            trailer_url="https://www.youtube.com/watch?v=zSWdZVtXT7E",
        )
        db.add_series(
            "2001",
            "",
            "📺 <b>Dark</b>\n📅 Yili: 2017\n🎭 Janri: Triller, Fantastika\n⭐ IMDb: 8.8",
            seasons_count=3,
            premium_level=1,
        )
        db.add_episode("2001", 1, 1, "ep_v1")
        return create_webapp(bot_username="uzfilm52_bot", demo_user_id=0)

    async def tearDownAsync(self):
        db.DB_NAME = self._old_db
        config.SITE_URL = self._old_site_url
        config.SITE_NAME = self._old_site_name
        self.tmp.cleanup()
        await super().tearDownAsync()

    async def test_home_listings_search_and_app(self):
        r_home = await self.client.get("/")
        self.assertEqual(r_home.status, 200)
        home_html = await r_home.text()
        self.assertIn("UZFILM 52", home_html)
        self.assertIn("Interstellar", home_html)
        self.assertIn("application/ld+json", home_html)
        self.assertIn("https://uzfilm52.uz/", home_html)
        self.assertIn("google-site-verification", home_html)
        self.assertIn("telegram-web-app.js", home_html)

        r_movies = await self.client.get("/kinolar")
        self.assertEqual(r_movies.status, 200)
        self.assertIn("Interstellar", await r_movies.text())

        r_series = await self.client.get("/seriallar")
        self.assertEqual(r_series.status, 200)
        self.assertIn("Dark", await r_series.text())

        r_genre = await self.client.get("/janr/fantastika")
        self.assertEqual(r_genre.status, 200)
        g_html = await r_genre.text()
        self.assertIn("Interstellar", g_html)
        self.assertIn("Dark", g_html)

        r_year = await self.client.get("/yil/old")
        self.assertEqual(r_year.status, 200)
        self.assertIn("Interstellar", await r_year.text())

        r_search = await self.client.get("/qidiruv?q=интерстеллар")
        self.assertEqual(r_search.status, 200)
        s_html = await r_search.text()
        self.assertIn("Interstellar", s_html)
        self.assertIn("noindex, follow", s_html)

        r_app = await self.client.get("/app")
        self.assertEqual(r_app.status, 200)
        self.assertIn("UZFILM", await r_app.text())

    async def test_detail_canonical_redirect_and_seo_tags(self):
        r_redir = await self.client.get("/kino/1051", allow_redirects=False)
        self.assertEqual(r_redir.status, 301)
        self.assertEqual(r_redir.headers["Location"], "/kino/1051-interstellar-2014")

        r_det = await self.client.get("/kino/1051-interstellar-2014")
        self.assertEqual(r_det.status, 200)
        html = await r_det.text()
        self.assertIn("https://t.me/uzfilm52_bot?start=1051", html)
        self.assertIn("https://www.youtube-nocookie.com/embed/zSWdZVtXT7E", html)
        self.assertIn('"@type": "Movie"', html)
        self.assertIn('"@type": "FAQPage"', html)
        self.assertIn('"@type": "BreadcrumbList"', html)
        self.assertIn("https://uzfilm52.uz/kino/1051-interstellar-2014", html)

        r_ser = await self.client.get("/serial/2001-dark-2017")
        self.assertEqual(r_ser.status, 200)
        ser_html = await r_ser.text()
        self.assertIn("1-m 1-qism", ser_html)
        self.assertIn('"@type": "TVSeries"', ser_html)

    async def test_sitemap_robots_and_poster_cache(self):
        r_sm = await self.client.get("/sitemap.xml")
        self.assertEqual(r_sm.status, 200)
        self.assertIn("xml", r_sm.content_type)
        xml = await r_sm.text()
        self.assertIn("https://uzfilm52.uz/kino/1051-interstellar-2014", xml)
        self.assertIn("https://uzfilm52.uz/serial/2001-dark-2017", xml)
        self.assertIn("https://uzfilm52.uz/janr/fantastika", xml)

        r_rb = await self.client.get("/robots.txt")
        self.assertEqual(r_rb.status, 200)
        rb = await r_rb.text()
        self.assertIn("Sitemap: https://uzfilm52.uz/sitemap.xml", rb)
        self.assertIn("Disallow: /api/", rb)

        r_poster = await self.client.get("/api/poster/movie/1051")
        self.assertEqual(r_poster.status, 200)
        self.assertIn("max-age=", r_poster.headers.get("Cache-Control", ""))


if __name__ == "__main__":
    unittest.main()
