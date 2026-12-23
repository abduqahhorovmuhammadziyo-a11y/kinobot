"""11-bosqich: Tez Forward → Avto-Import (1 yoki 2 ta 720p+1080p video + saqlash kanali caption) testlari."""

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import db
from handlers import quick_import as qi
from services.hooks import hooks
from services.metadata import format_storage_caption
from services.quick_import import parse_video_metadata


def _run_coro(coro):
    """Windows sandbox loopback-socket cheklovisiz sodda korutinani sinxron bajarish."""
    try:
        while True:
            coro.send(None)
    except StopIteration as stop:
        return stop.value


def _fake_msg(msg_id: int, file_id: str, caption: str | None = None, file_name: str | None = None, bot=None):
    return SimpleNamespace(
        message_id=msg_id,
        chat=SimpleNamespace(id=111),
        from_user=SimpleNamespace(id=111),
        bot=bot or MagicMock(),
        caption=caption,
        media_group_id=None,
        video=SimpleNamespace(file_id=file_id, file_name=file_name, cover=None, thumbnail=None),
        forward_origin=None,
        forward_from_chat=None,
        forward_from_message_id=None,
        answer=AsyncMock(),
    )


class Stage11QuickImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test_stage11.db")
        self._old_db = db.DB_NAME
        db.DB_NAME = self.db_path
        db.init_db()
        qi.QUICK_DRAFTS.clear()
        qi._MEDIA_GROUP_BUFFERS.clear()
        self._old_bot_username = hooks.bot_username
        hooks.bot_username = "uzfilm_bot"

    def tearDown(self):
        db.DB_NAME = self._old_db
        hooks.bot_username = self._old_bot_username
        qi.QUICK_DRAFTS.clear()
        qi._MEDIA_GROUP_BUFFERS.clear()
        self.tmp.cleanup()

    def test_get_next_free_code_movies_series_and_reserved(self):
        self.assertEqual(db.get_next_free_code(), "1001")

        db.add_movie("1050", "p1", "v1", "🎬 Test")
        db.add_series("1052", "p2", "📺 Serial", 2)
        db.add_movie("vip_special", "p3", "v3", "🎬 Non-numeric")
        self.assertEqual(db.get_next_free_code(), "1053")

        # Parallel forward qilingan qoralamalardagi band kodlarni ham hisobga oladi
        self.assertEqual(db.get_next_free_code(reserved={"1053", "1054"}), "1055")

    def test_parse_asilmedia_and_uzbek_captions(self):
        cap1 = (
            "🎬 O'rgimchak odam: Uyga yo'l yo'q (2021)\n"
            "🎭 Janri: Fantastika, Jangari\n"
            "🌐 Tili: O'zbek tilida\n"
            "📀 Sifati: 1080p Full HD\n\n"
            "👉 @Asilmedia_net\n#premyera #tarjima"
        )
        r1 = parse_video_metadata(cap1)
        self.assertEqual(r1["title"], "O'rgimchak odam: Uyga yo'l yo'q")
        self.assertEqual(r1["year"], 2021)
        self.assertEqual(r1["query"], "O'rgimchak odam: Uyga yo'l yo'q 2021")
        self.assertEqual(r1["source"], "caption")

        cap2 = "Nomi: Qora ritsar\nYili: 2008\nDavlat: AQSH\n@asilmedia_org"
        r2 = parse_video_metadata(cap2)
        self.assertEqual(r2["title"], "Qora ritsar")
        self.assertEqual(r2["year"], 2008)

        cap3 = "<b>Yulduzlararo</b> (2014) | 720p | O'zbek tilida | Asilmedia.net\nKanalimiz: https://t.me/asilmedia"
        r3 = parse_video_metadata(cap3)
        self.assertEqual(r3["title"], "Yulduzlararo")
        self.assertEqual(r3["year"], 2014)

        cap4 = "🔥 PREMYERA! Avatar: Suv yo'li (2022) [1080p] O'zbek tilida"
        r4 = parse_video_metadata(cap4)
        self.assertEqual(r4["title"], "Avatar: Suv yo'li")
        self.assertEqual(r4["year"], 2022)

        cap5 = "Kino nomi: Интерстеллар / Interstellar (2014)\nSifati: FullHD"
        r5 = parse_video_metadata(cap5)
        self.assertEqual(r5["title"], "Interstellar")
        self.assertEqual(r5["year"], 2014)

        cap5b = "Kino nomi: O'rgimchak odam / Spider-Man (2002)"
        r5b = parse_video_metadata(cap5b)
        self.assertEqual(r5b["title"], "Spider-Man")
        self.assertEqual(r5b["year"], 2002)

        cap6 = "🔥 1917 (2019) 1080p O'zbek tilida"
        r6 = parse_video_metadata(cap6)
        self.assertEqual(r6["title"], "1917")
        self.assertEqual(r6["year"], 2019)

    def test_parse_filename_fallback(self):
        promo_only = "Asilmedia.net\n@asilmedia_org\n#premyera #tarjima\nhttps://t.me/asilmedia"
        r1 = parse_video_metadata(promo_only, "Interstellar.2014.1080p.WEB-DL.x264.mp4")
        self.assertEqual(r1["source"], "file_name")
        self.assertEqual(r1["title"], "Interstellar")
        self.assertEqual(r1["year"], 2014)

        r2 = parse_video_metadata("", "Asilmedia.net_Qasoskorlar_4_Intiho_2019_720p_O'zbek_tilida.mp4")
        self.assertEqual(r2["source"], "file_name")
        self.assertEqual(r2["title"], "Qasoskorlar 4 Intiho")
        self.assertEqual(r2["year"], 2019)

    def test_format_storage_caption_and_pair_extraction(self):
        base = "🎬 <b>Interstellar</b>\n📅 Yili: 2014\n\n🔢 Kino kodi: <code>1051</code>\n🤖 Bot: @uzfilm_bot"
        cap_hd = format_storage_caption(base, "1051", "uzfilm_bot", quality="1080p Full HD")
        self.assertIn("🎞 Sifat: <b>1080p Full HD</b>", cap_hd)
        self.assertLess(cap_hd.index("1080p Full HD"), cap_hd.index("Kino kodi"))
        # Takrorlanmaydi
        again = format_storage_caption(cap_hd, "1051", "uzfilm_bot", quality="1080p Full HD")
        self.assertEqual(again.count("1080p Full HD"), 1)

        # 2 ta video teskari tartibda kelsa ham message_id bo'yicha 1-si 720p, 2-si 1080p
        m2 = _fake_msg(202, "vid_1080", caption=None, file_name="Interstellar.1080p.mp4")
        m1 = _fake_msg(201, "vid_720", caption="🎬 Interstellar (2014)", file_name="Interstellar.720p.mp4")
        grouped = qi._extract_group_inputs([m2, m1])
        self.assertEqual(grouped["source_video_file_id"], "vid_720")
        self.assertEqual(grouped["source_hd_video_file_id"], "vid_1080")
        self.assertEqual(grouped["caption"], "🎬 Interstellar (2014)")

        # 1 ta video -> 1080p yo'q
        single = qi._extract_group_inputs([m1])
        self.assertEqual(single["source_video_file_id"], "vid_720")
        self.assertIsNone(single["source_hd_video_file_id"])

    def test_draft_keyboard_caption_and_pair_commit_with_storage_captions(self):
        async def run():
            db.add_movie("1050", "p0", "v0", "🎬 Old")
            draft = {
                "draft_id": "abc12345",
                "admin_id": 1,
                "code": "1051",
                "source_video_file_id": "src_720",
                "source_video_origin_chat_id": None,
                "source_video_origin_msg_id": None,
                "source_hd_video_file_id": "src_1080",
                "source_hd_origin_chat_id": None,
                "source_hd_origin_msg_id": None,
                "video_file_id": None,
                "hd_video_file_id": None,
                "poster_file_id": "poster_1",
                "base_info": "🎬 <b>Yulduzlararo</b>\n📅 Yili: 2014\n\n" + ("A" * 1000),
                "info": "",
                "meta": {"title": "Yulduzlararo", "year": 2014},
                "trailer_url": "https://www.youtube.com/watch?v=zSWdZVtXT7E",
                "candidates": [{"id": 1}, {"id": 2}],
                "detected_query": "Yulduzlararo 2014",
                "used_query": "Interstellar",
                "translation_provider": "gemini",
                "tmdb_matched": True,
                "saved_level": None,
                "saving": False,
                "announced": False,
                "created_at": 1.0,
            }
            preview = qi._draft_preview_caption(draft)
            self.assertLessEqual(len(preview), 1024)
            self.assertIn("1051", draft["info"])
            self.assertIn("@uzfilm_bot", draft["info"])

            kb = qi._draft_keyboard(draft)
            btn_texts = [b.text for row in kb.inline_keyboard for b in row]
            self.assertIn("✅ Saqlash (Oddiy)", btn_texts)
            self.assertIn("💎 Saqlash (Premium)", btn_texts)
            self.assertIn("📢 Kanalga e'lon", btn_texts)
            self.assertIn("✅ 1080p tayyor", btn_texts)
            self.assertIn("▶️ Treyler", btn_texts)

            # Saqlashda 1051 band bo'lsa -> 1052 ga suriladi va IKKALA video ham kino ma'lumoti bilan saqlanadi
            db.add_movie("1051", "px", "vx", "🎬 Taken")
            sent_calls = []

            async def fake_send_video(chat_id, video, caption=None, parse_mode=None):
                sent_calls.append({"chat_id": chat_id, "video": video, "caption": caption, "parse_mode": parse_mode})
                return SimpleNamespace(video=SimpleNamespace(file_id=f"stored_{video}"))

            fake_bot = MagicMock()
            fake_bot.send_video = AsyncMock(side_effect=fake_send_video)

            saved_code, bumped = await qi._commit_draft(fake_bot, draft, level=1)
            self.assertTrue(bumped)
            self.assertEqual(saved_code, "1052")
            self.assertEqual(len(sent_calls), 2)
            # 1-video: 720p + kino ma'lumoti + kod + @bot
            self.assertEqual(sent_calls[0]["video"], "src_720")
            self.assertIn("Yulduzlararo", sent_calls[0]["caption"])
            self.assertIn("720p", sent_calls[0]["caption"])
            self.assertIn("1052", sent_calls[0]["caption"])
            self.assertIn("@uzfilm_bot", sent_calls[0]["caption"])
            # 2-video: 1080p Full HD + kino ma'lumoti + kod + @bot
            self.assertEqual(sent_calls[1]["video"], "src_1080")
            self.assertIn("1080p Full HD", sent_calls[1]["caption"])
            self.assertIn("1052", sent_calls[1]["caption"])
            self.assertIn("@uzfilm_bot", sent_calls[1]["caption"])

            stored = db.get_movie("1052")
            self.assertEqual(stored["video_file_id"], "stored_src_720")
            self.assertEqual(stored["hd_video_file_id"], "stored_src_1080")
            self.assertEqual(stored["premium_level"], 1)

        _run_coro(run())

    def test_single_video_forward_no_hd_and_saved_with_caption(self):
        async def run():
            db.add_movie("1050", "p0", "v0", "🎬 Old")

            # Oddiy foydalanuvchi ignor qilinadi
            non_admin_msg = _fake_msg(1, "v_user")
            non_admin_msg.from_user.id = 999999
            with patch.object(qi, "ADMIN_IDS", [111]):
                await qi.quick_forward_video(non_admin_msg)
            non_admin_msg.answer.assert_not_called()

            status_msg = MagicMock()
            status_msg.edit_text = AsyncMock()
            status_msg.delete = AsyncMock()

            admin_bot = MagicMock()
            admin_bot.send_video = AsyncMock(return_value=SimpleNamespace(video=SimpleNamespace(file_id="storage_vid_1051")))
            admin_bot.send_photo = AsyncMock(return_value=SimpleNamespace(photo=[SimpleNamespace(file_id="tg_poster_1051")]))

            admin_msg = _fake_msg(10, "orig_vid", caption="🎬 Yulduzlararo (2014)\n@Asilmedia_net", file_name="Interstellar.2014.mp4", bot=admin_bot)
            admin_msg.answer = AsyncMock(return_value=status_msg)

            fake_tmdb_result = {
                "tmdb_id": 157336,
                "title": "Yulduzlararo",
                "year": 2014,
                "genres": "Fantastika, Drama",
                "language": "O'zbekcha",
                "rating_imdb": 8.4,
                "poster_url": "https://image.tmdb.org/t/p/w780/test.jpg",
                "trailer_url": "https://www.youtube.com/watch?v=zSWdZVtXT7E",
                "translation_provider": "gemini",
                "info": "🎬 <b>Yulduzlararo</b>\n📅 Yili: 2014",
            }
            fake_cands = [{"id": 157336, "title": "Interstellar", "year": 2014, "search_query": "Interstellar"}]

            with patch.object(qi, "ADMIN_IDS", [111]), \
                 patch.object(qi, "TMDB_API_KEY", "test_key"), \
                 patch.object(qi, "search_tmdb_candidates", new=AsyncMock(return_value=fake_cands)), \
                 patch.object(qi, "fetch_tmdb_details", new=AsyncMock(return_value=fake_tmdb_result)), \
                 patch.object(qi, "download_poster", new=AsyncMock(return_value=b"fakejpeg")):
                await qi.quick_forward_video(admin_msg)

            # Saqlash tugmasi bosilmaguncha storage kanaliga yuklanmaydi (orphan video qolmaydi)
            admin_bot.send_video.assert_not_awaited()
            self.assertEqual(len(qi.QUICK_DRAFTS), 1)
            draft = next(iter(qi.QUICK_DRAFTS.values()))
            self.assertEqual(draft["code"], "1051")
            self.assertIsNone(draft["source_hd_video_file_id"])

            # Kanalga e'lon tugmasi -> kino ma'lumoti bilan saqlash kanaliga yuboradi va e'lon qiladi
            cb = MagicMock()
            cb.from_user.id = 111
            cb.bot = admin_bot
            cb.data = f"qi_pub:{draft['draft_id']}"
            cb.answer = AsyncMock()
            cb.message.photo = [True]
            cb.message.edit_reply_markup = AsyncMock()
            cb.message.answer = AsyncMock()

            old_hook = hooks.announce_movie_photo
            hooks.announce_movie_photo = AsyncMock(return_value="✅ Rasm 1/1 ta kanalga e'lon qilindi!")
            try:
                with patch.object(qi, "ADMIN_IDS", [111]):
                    await qi.quick_import_publish(cb)
                hooks.announce_movie_photo.assert_awaited_once_with("1051")
            finally:
                hooks.announce_movie_photo = old_hook

            admin_bot.send_video.assert_awaited_once()
            call_kwargs = admin_bot.send_video.await_args.kwargs
            self.assertIn("Yulduzlararo", call_kwargs["caption"])
            self.assertIn("1051", call_kwargs["caption"])
            self.assertIn("@uzfilm_bot", call_kwargs["caption"])
            self.assertNotIn("1080p", call_kwargs["caption"])

            saved = db.get_movie("1051")
            self.assertEqual(saved["video_file_id"], "storage_vid_1051")
            self.assertIsNone(saved["hd_video_file_id"])
            self.assertTrue(draft["announced"])

            # 0/1 xatolik qaytarsa draft["announced"] False qolishi kerak (soxta "e'lon qilindi" bo'lmasligi uchun)
            draft["announced"] = False
            hooks.announce_movie_photo = AsyncMock(return_value="⚠️ Rasm 0/1 ta kanalga yuborildi.\n\nXatolar:\n• Test: error")
            try:
                with patch.object(qi, "ADMIN_IDS", [111]):
                    await qi.quick_import_publish(cb)
            finally:
                hooks.announce_movie_photo = old_hook
            self.assertFalse(draft["announced"])

        _run_coro(run())


if __name__ == "__main__":
    unittest.main()
