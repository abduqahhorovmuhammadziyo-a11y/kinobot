"""Tez Forward → Avto-Import handlerlari (1 yoki 2 ta 720p+1080p video birga yuborish)."""

import asyncio
import io
import secrets
import time
from html import escape

from aiogram import Bot, Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from config import (
    ADMIN_IDS,
    CONTENT_LEVEL_NAMES,
    MOVIE_STORAGE_CHANNEL_ID,
    TMDB_API_KEY,
    TMDB_DEFAULT_CONTENT_LANGUAGE,
)
from db import add_movie, get_movie, get_next_free_code, get_series, set_movie_hd
from services.hooks import hooks
from services.metadata import append_movie_footer, format_storage_caption
from services.quick_import import parse_video_metadata
from services.tmdb import (
    build_tmdb_caption,
    download_poster,
    extract_meta_dict,
    fetch_tmdb_details,
    search_tmdb_candidates,
)

router = Router(name="quick_import")

BTN_QUICK_IMPORT = "⚡ Tez import"

# Admin parallel ravishda bir nechta video/albom forward qila olishi uchun xotiradagi qoralamalar
QUICK_DRAFTS: dict[str, dict] = {}
_MAX_DRAFTS = 100

# 2 ta video birga (albom / media_group) yuborilganda ularni yig'ish uchun bufer
_MEDIA_GROUP_BUFFERS: dict[str, dict] = {}
MEDIA_GROUP_WAIT_SECONDS = 0.8


class QuickImport(StatesGroup):
    waiting_query = State()
    waiting_code = State()
    waiting_hd = State()


def _is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def _code_exists(code: str) -> bool:
    return get_movie(code) is not None or get_series(code) is not None


def _reserved_codes() -> set[str]:
    return {d["code"] for d in QUICK_DRAFTS.values() if d.get("code") and d.get("saved_level") is None}


def _prune_drafts():
    if len(QUICK_DRAFTS) <= _MAX_DRAFTS:
        return
    ordered = sorted(QUICK_DRAFTS.items(), key=lambda kv: kv[1].get("created_at", 0))
    for k, _ in ordered[: len(QUICK_DRAFTS) - _MAX_DRAFTS]:
        QUICK_DRAFTS.pop(k, None)


def _video_cover_id(video) -> str | None:
    cover = getattr(video, "cover", None)
    if cover:
        return cover[-1].file_id
    thumb = getattr(video, "thumbnail", None) or getattr(video, "thumb", None)
    return thumb.file_id if thumb else None


def _origin_info(message: Message) -> tuple[int | None, int | None]:
    """Agar video kanaldan forward qilingan bo'lsa (chat_id, message_id) ni qaytaradi."""
    origin = getattr(message, "forward_origin", None)
    origin_chat = getattr(origin, "chat", None) or getattr(message, "forward_from_chat", None)
    origin_chat_id = getattr(origin_chat, "id", None) if origin_chat else None
    origin_msg_id = getattr(origin, "message_id", None) or getattr(message, "forward_from_message_id", None)
    return origin_chat_id, origin_msg_id


def _has_hd(draft: dict) -> bool:
    return bool(draft.get("hd_video_file_id") or draft.get("source_hd_video_file_id"))


def _extract_group_inputs(messages: list[Message]) -> dict:
    """1 yoki 2+ videoli xabar/albomdan tartiblangan asosiy (720p), HD (1080p), caption va muqovani ajratadi."""
    ordered = sorted(messages, key=lambda m: getattr(m, "message_id", 0))
    main_msg = ordered[0]
    hd_msg = ordered[1] if len(ordered) >= 2 else None

    caption = None
    for m in ordered:
        if m.caption and m.caption.strip():
            caption = m.caption
            break

    file_name = None
    for m in ordered:
        fn = getattr(m.video, "file_name", None)
        if fn:
            file_name = fn
            break

    cover_id = None
    for m in ordered:
        cid = _video_cover_id(m.video)
        if cid:
            cover_id = cid
            break

    main_origin_chat, main_origin_msg = _origin_info(main_msg)
    hd_origin_chat, hd_origin_msg = _origin_info(hd_msg) if hd_msg else (None, None)

    return {
        "chat_id": main_msg.chat.id,
        "user_id": main_msg.from_user.id,
        "bot": main_msg.bot,
        "reply_target": main_msg,
        "count": len(ordered),
        "caption": caption,
        "file_name": file_name,
        "auto_poster_id": cover_id,
        "source_video_file_id": main_msg.video.file_id,
        "source_video_origin_chat_id": main_origin_chat,
        "source_video_origin_msg_id": main_origin_msg,
        "source_hd_video_file_id": hd_msg.video.file_id if hd_msg else None,
        "source_hd_origin_chat_id": hd_origin_chat,
        "source_hd_origin_msg_id": hd_origin_msg,
    }


def _build_fallback_info(title: str, year: int | None) -> tuple[str, dict]:
    clean_title = (title or "").strip() or "Yangi kino"
    language = TMDB_DEFAULT_CONTENT_LANGUAGE or None
    info = build_tmdb_caption(
        title=clean_title,
        year=year,
        language=language,
        kind="movie",
    )
    meta = {
        "title": clean_title,
        "year": year,
        "language": language,
    }
    return info, meta


async def _search_tmdb_smart(query: str, title: str, year: int | None) -> tuple[list[dict], dict | None, str]:
    """O'zbekcha/inglizcha nom + yil bilan qidiradi; yil bilan topilmasa, yilsiz qayta urinib ko'radi."""
    if not TMDB_API_KEY:
        return [], None, ""
    attempts = []
    if query:
        attempts.append(query)
    if title and title.casefold() != query.casefold():
        attempts.append(title)
    if not attempts:
        return [], None, ""

    candidates: list[dict] = []
    for attempt in attempts:
        try:
            candidates = await search_tmdb_candidates(attempt, kind="movie", limit=6)
        except Exception:
            candidates = []
        if candidates:
            break

    if not candidates:
        return [], None, ""

    first = candidates[0]
    used_q = (first.get("search_query") or "").strip()
    result = first.get("details")
    if not result:
        try:
            result = await fetch_tmdb_details(first["id"], kind=first.get("kind", "movie"))
        except Exception:
            result = None
    return candidates, result, used_q


def _draft_preview_caption(draft: dict) -> str:
    """Kartochka matnini (kod + @bot footer bilan) Telegram 1024-belgi limitiga moslab qaytaradi."""
    bot_username = hooks.bot_username
    base_info = draft.get("base_info") or ""
    code = draft["code"]
    full_info = append_movie_footer(base_info, code, bot_username, max_len=900)
    draft["info"] = append_movie_footer(base_info, code, bot_username, max_len=950)

    if draft.get("tmdb_matched"):
        tr_tag = {
            "gemini": " • Gemini UZ",
            "google": " • Google UZ",
            "uz_native": " • TMDB UZ",
        }.get(draft.get("translation_provider") or "", "")
        status = f"⚡ <b>Avto-Import</b>{tr_tag}"
        if draft.get("used_query") and draft.get("detected_query"):
            if draft["used_query"].casefold() != draft["detected_query"].casefold():
                status += f" (<i>{escape(draft['used_query'][:24])}</i>)"
    else:
        status = "⚡ <b>Avto-Import</b> • <i>TMDB topilmadi</i>"

    if _has_hd(draft):
        status += " • 🎞 720p + 1080p"
    else:
        status += " • 1080p yo'q"

    if draft.get("trailer_url"):
        status += " • ▶️ Treyler"

    header = status + "\n\n"
    if len(header) + len(full_info) <= 1024:
        return header + full_info
    return draft["info"][:1024]


def _draft_keyboard(draft: dict) -> InlineKeyboardMarkup:
    did = draft["draft_id"]
    code = draft["code"]
    saved_level = draft.get("saved_level")
    t_url = (draft.get("trailer_url") or "").strip()
    has_hd = _has_hd(draft)
    rows: list[list[InlineKeyboardButton]] = []

    if saved_level is None:
        rows.append([
            InlineKeyboardButton(text="✅ Saqlash (Oddiy)", callback_data=f"qi_save:{did}:0"),
            InlineKeyboardButton(text="💎 Saqlash (Premium)", callback_data=f"qi_save:{did}:1"),
        ])
        hd_label = "✅ 1080p tayyor" if has_hd else "🎞 1080p qo'shish"
        rows.append([
            InlineKeyboardButton(text="📢 Kanalga e'lon", callback_data=f"qi_pub:{did}"),
            InlineKeyboardButton(text=hd_label, callback_data=f"qi_hd:{did}"),
        ])

        edit_row = []
        alts = draft.get("candidates") or []
        if len(alts) > 1:
            edit_row.append(InlineKeyboardButton(text=f"🔀 Variant ({len(alts)})", callback_data=f"qi_alts:{did}"))
        edit_row.append(InlineKeyboardButton(text="🔎 Boshqa nom", callback_data=f"qi_retry:{did}"))
        edit_row.append(InlineKeyboardButton(text=f"✏️ #{code}", callback_data=f"qi_code:{did}"))
        rows.append(edit_row)

        bottom_row = [InlineKeyboardButton(text="✨ AI Post", callback_data=f"ai_post:{code}")]
        if t_url.startswith(("https://", "http://")):
            bottom_row.append(InlineKeyboardButton(text="▶️ Treyler", url=t_url))
        bottom_row.append(InlineKeyboardButton(text="🗑 Bekor qilish", callback_data=f"qi_cancel:{did}"))
        rows.append(bottom_row)
    else:
        badge = "💎 Premium" if saved_level >= 1 else "🆓 Oddiy"
        rows.append([InlineKeyboardButton(
            text=f"✅ Saqlandi ({badge}) • #{code}",
            callback_data="noop",
        )])
        pub_row = []
        if draft.get("announced"):
            pub_row.append(InlineKeyboardButton(text="✅ Kanalga e'lon qilindi", callback_data="noop"))
        else:
            pub_row.append(InlineKeyboardButton(text="📢 Kanalga e'lon", callback_data=f"qi_pub:{did}"))
        pub_row.append(InlineKeyboardButton(text="🎥 Video e'lon", callback_data=f"announce_video:movie:{code}"))
        rows.append(pub_row)
        extra_row = [
            InlineKeyboardButton(
                text="✅ 1080p tayyor" if has_hd else "🎞 1080p qo'shish",
                callback_data=f"qi_hd:{did}",
            ),
            InlineKeyboardButton(text="✨ AI Post", callback_data=f"ai_post:{code}"),
        ]
        if t_url.startswith(("https://", "http://")):
            extra_row.append(InlineKeyboardButton(text="▶️ Treyler", url=t_url))
        rows.append(extra_row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send_draft_card(bot: Bot, chat_id: int, draft: dict, poster_bytes: bytes | None = None):
    caption = _draft_preview_caption(draft)
    kb = _draft_keyboard(draft)
    poster_id = draft.get("poster_file_id")

    if poster_bytes and not poster_id:
        sent = await bot.send_photo(
            chat_id,
            BufferedInputFile(poster_bytes, filename="tmdb_poster.jpg"),
            caption=caption,
            parse_mode="HTML",
            reply_markup=kb,
        )
        draft["poster_file_id"] = sent.photo[-1].file_id
        return sent

    if poster_id:
        try:
            return await bot.send_photo(
                chat_id,
                poster_id,
                caption=caption,
                parse_mode="HTML",
                reply_markup=kb,
            )
        except Exception:
            pass

    return await bot.send_message(
        chat_id,
        caption,
        parse_mode="HTML",
        reply_markup=kb,
    )


def _ensure_draft_code_free(draft: dict) -> tuple[str, bool]:
    """Saqlashdan oldin kod band bo'lib qolgan bo'lsa keyingi bo'sh kodni beradi."""
    code = draft["code"]
    if _code_exists(code):
        reserved = _reserved_codes() - {code}
        new_code = get_next_free_code(reserved=reserved)
        draft["code"] = new_code
        draft["info"] = append_movie_footer(draft["base_info"], new_code, hooks.bot_username, max_len=950)
        return new_code, True
    draft["info"] = append_movie_footer(draft["base_info"], code, hooks.bot_username, max_len=950)
    return code, False


async def _store_video_with_caption(
    bot: Bot,
    source_file_id: str,
    caption: str,
    origin_chat_id: int | None = None,
    origin_msg_id: int | None = None,
) -> str:
    """Videoni MOVIE_STORAGE_CHANNEL_ID ga to'liq kino ma'lumoti bilan saqlaydi."""
    if origin_chat_id == MOVIE_STORAGE_CHANNEL_ID:
        if origin_msg_id:
            try:
                await bot.edit_message_caption(
                    chat_id=MOVIE_STORAGE_CHANNEL_ID,
                    message_id=origin_msg_id,
                    caption=caption,
                    parse_mode="HTML",
                )
            except Exception:
                pass
        return source_file_id

    sent = await bot.send_video(
        chat_id=MOVIE_STORAGE_CHANNEL_ID,
        video=source_file_id,
        caption=caption,
        parse_mode="HTML",
    )
    return sent.video.file_id


async def _commit_draft(bot: Bot, draft: dict, level: int) -> tuple[str, bool]:
    """Qoralamani bazaga va MOVIE_STORAGE_CHANNEL_ID ga to'liq kino ma'lumoti bilan saqlaydi."""
    code, bumped = _ensure_draft_code_free(draft)
    has_hd = _has_hd(draft)

    # 1) Asosiy (720p) videoni kino ma'lumotlari bilan saqlash kanaliga yuborish
    if not draft.get("video_file_id"):
        src_vid = draft.get("source_video_file_id")
        if not src_vid:
            raise ValueError("Asosiy video topilmadi.")
        cap_main = format_storage_caption(
            draft["info"], code, hooks.bot_username,
            quality="720p" if has_hd else None,
            max_len=1024,
        )
        draft["video_file_id"] = await _store_video_with_caption(
            bot,
            src_vid,
            cap_main,
            origin_chat_id=draft.get("source_video_origin_chat_id"),
            origin_msg_id=draft.get("source_video_origin_msg_id"),
        )

    # 2) Agar 1080p video biriktirilgan bo'lsa — uni ham kino ma'lumotlari bilan saqlash
    if draft.get("source_hd_video_file_id") and not draft.get("hd_video_file_id"):
        cap_hd = format_storage_caption(
            draft["info"], code, hooks.bot_username,
            quality="1080p Full HD",
            max_len=1024,
        )
        draft["hd_video_file_id"] = await _store_video_with_caption(
            bot,
            draft["source_hd_video_file_id"],
            cap_hd,
            origin_chat_id=draft.get("source_hd_origin_chat_id"),
            origin_msg_id=draft.get("source_hd_origin_msg_id"),
        )

    # 3) SQLite bazasiga saqlash
    add_movie(
        code,
        draft.get("poster_file_id"),
        draft["video_file_id"],
        draft["info"],
        level,
        draft.get("hd_video_file_id"),
        meta=draft.get("meta"),
        trailer_video_file_id=None,
        trailer_url=draft.get("trailer_url"),
    )
    draft["saved_level"] = level
    return code, bumped


async def _apply_tmdb_result_to_draft(bot: Bot, draft: dict, result: dict, used_q: str = "") -> bytes | None:
    draft["base_info"] = result["info"]
    draft["meta"] = extract_meta_dict(result)
    draft["trailer_url"] = (result.get("trailer_url") or "").strip() or None
    draft["used_query"] = used_q or draft.get("used_query") or ""
    draft["translation_provider"] = result.get("translation_provider")
    draft["tmdb_matched"] = True
    draft["poster_file_id"] = None
    poster_bytes = await download_poster(result.get("poster_url"))
    if poster_bytes:
        return poster_bytes
    if draft.get("auto_poster_id"):
        try:
            buf = io.BytesIO()
            await bot.download(draft["auto_poster_id"], destination=buf)
            return buf.getvalue()
        except Exception:
            pass
    return None


async def _process_quick_import_messages(messages: list[Message]):
    info = _extract_group_inputs(messages)
    bot: Bot = info["bot"]
    chat_id = info["chat_id"]
    count_label = "2 ta video (720p + 1080p)" if info["source_hd_video_file_id"] else "1 ta video"
    status_msg = await info["reply_target"].answer(
        f"⏳ <b>Avto-Import ({count_label}):</b> ma'lumotlar tahlil qilinmoqda...",
        parse_mode="HTML",
    )

    code = get_next_free_code(reserved=_reserved_codes())
    parsed = parse_video_metadata(info["caption"], info["file_name"])
    draft_id = secrets.token_hex(4)

    draft = {
        "draft_id": draft_id,
        "admin_id": info["user_id"],
        "code": code,
        "source_video_file_id": info["source_video_file_id"],
        "source_video_origin_chat_id": info["source_video_origin_chat_id"],
        "source_video_origin_msg_id": info["source_video_origin_msg_id"],
        "source_hd_video_file_id": info["source_hd_video_file_id"],
        "source_hd_origin_chat_id": info["source_hd_origin_chat_id"],
        "source_hd_origin_msg_id": info["source_hd_origin_msg_id"],
        "video_file_id": None,
        "hd_video_file_id": None,
        "auto_poster_id": info["auto_poster_id"],
        "poster_file_id": None,
        "base_info": "",
        "info": "",
        "meta": {},
        "trailer_url": None,
        "candidates": [],
        "detected_query": parsed["query"],
        "detected_title": parsed["title"],
        "detected_year": parsed["year"],
        "source": parsed["source"],
        "used_query": "",
        "translation_provider": None,
        "tmdb_matched": False,
        "saved_level": None,
        "saving": False,
        "announced": False,
        "created_at": time.time(),
    }

    poster_bytes: bytes | None = None
    if parsed["query"] and TMDB_API_KEY:
        try:
            await status_msg.edit_text(
                f"🔎 <b>«{escape(parsed['query'][:50])}»</b> TMDB dan qidirilmoqda...",
                parse_mode="HTML",
            )
        except Exception:
            pass
        candidates, result, used_q = await _search_tmdb_smart(
            parsed["query"], parsed["title"], parsed["year"]
        )
        draft["candidates"] = candidates
        if result:
            poster_bytes = await _apply_tmdb_result_to_draft(bot, draft, result, used_q)

    if not draft["tmdb_matched"]:
        fallback_info, fallback_meta = _build_fallback_info(parsed["title"], parsed["year"])
        draft["base_info"] = fallback_info
        draft["meta"] = fallback_meta
        if info["auto_poster_id"]:
            try:
                buf = io.BytesIO()
                await bot.download(info["auto_poster_id"], destination=buf)
                poster_bytes = buf.getvalue()
            except Exception:
                poster_bytes = None

    QUICK_DRAFTS[draft_id] = draft
    _prune_drafts()

    try:
        await status_msg.delete()
    except Exception:
        pass
    await _send_draft_card(bot, chat_id, draft, poster_bytes=poster_bytes)


async def _flush_media_group(mgid: str):
    try:
        await asyncio.sleep(MEDIA_GROUP_WAIT_SECONDS)
    except asyncio.CancelledError:
        return
    entry = _MEDIA_GROUP_BUFFERS.pop(mgid, None)
    if not entry or not entry["messages"]:
        return
    await _process_quick_import_messages(entry["messages"])


@router.message(Command("import"), F.chat.type == "private")
@router.message(F.text == BTN_QUICK_IMPORT, F.chat.type == "private", default_state)
async def quick_import_help(message: Message):
    if not _is_admin(message.from_user.id):
        return
    next_code = get_next_free_code(reserved=_reserved_codes())
    tmdb_status = "✅ Ulangan" if TMDB_API_KEY else "⚠️ .env da TMDB_API_KEY yo'q"
    await message.answer(
        "⚡ <b>Tez Forward → Avto-Import</b>\n\n"
        "• <b>1 ta video</b> yuborsangiz — oddiy kino bo'lib saqlanadi (<b>1080p yo'q</b>).\n"
        "• <b>2 ta videoni birga (albom)</b> yuborsangiz — <b>1-si 720p</b>, <b>2-si 1080p</b> sifatida avtomatik biriktiriladi!\n\n"
        "Bot o'zi avtomatik:\n"
        f"• Keyingi bo'sh kodni qo'yadi (hozir: <code>{next_code}</code>)\n"
        "• Caption/fayl nomidan film nomini ajratadi\n"
        f"• TMDB’dan poster, tavsif, janr, yil, reyting va treylerni topadi ({tmdb_status})\n"
        "• Tagiga kino kodi + @bot manzilini qo'shadi\n"
        "• Saqlash bosilganda videolarni <b>to'liq kino ma'lumotlari bilan</b> saqlash kanaliga va bazaga joylaydi\n\n"
        "<i>Sizga faqat tayyor kartochkada 1 ta tugma bosish qoladi!</i>",
        parse_mode="HTML",
    )


@router.message(F.chat.type == "private", default_state, F.video)
async def quick_forward_video(message: Message):
    if not _is_admin(message.from_user.id):
        return

    mgid = message.media_group_id
    if not mgid:
        await _process_quick_import_messages([message])
        return

    # Albom: 2 ta video birga kelganda qisqa kutib, bitta kartochka yasaymiz
    entry = _MEDIA_GROUP_BUFFERS.get(mgid)
    if entry is None:
        entry = {"messages": [], "task": None}
        _MEDIA_GROUP_BUFFERS[mgid] = entry
    entry["messages"].append(message)
    if entry["task"] and not entry["task"].done():
        entry["task"].cancel()
    entry["task"] = asyncio.create_task(_flush_media_group(mgid))


@router.callback_query(F.data.startswith("qi_save:"))
async def quick_import_save(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer()
        return
    _, did, level_raw = parts
    draft = QUICK_DRAFTS.get(did)
    if not draft:
        await callback.answer("⏱ Bu qoralama muddati tugagan. Videoni qayta forward qiling.", show_alert=True)
        return
    if draft.get("saved_level") is not None:
        await callback.answer(f"ℹ️ Bu kino allaqachon #{draft['code']} bilan saqlangan.", show_alert=True)
        return
    if draft.get("saving"):
        await callback.answer("⏳ Saqlanmoqda, kuting...")
        return
    try:
        level = int(level_raw)
    except ValueError:
        return
    if level not in CONTENT_LEVEL_NAMES:
        return

    draft["saving"] = True
    try:
        code, bumped = await _commit_draft(callback.bot, draft, level)
    except Exception as e:
        draft["saving"] = False
        await callback.answer("⚠️ Saqlashda xato!", show_alert=True)
        await callback.message.answer(
            f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: <code>{escape(str(e)[:250])}</code>",
            parse_mode="HTML",
        )
        return
    finally:
        draft["saving"] = False

    new_kb = _draft_keyboard(draft)
    try:
        if bumped:
            new_cap = _draft_preview_caption(draft)
            if callback.message.photo:
                await callback.message.edit_caption(caption=new_cap, parse_mode="HTML", reply_markup=new_kb)
            else:
                await callback.message.edit_text(text=new_cap, parse_mode="HTML", reply_markup=new_kb)
        else:
            await callback.message.edit_reply_markup(reply_markup=new_kb)
    except Exception:
        pass

    hd_note = " (720p + 1080p)" if draft.get("hd_video_file_id") else ""
    note = f"✅ #{code} saqlandi{hd_note} ({CONTENT_LEVEL_NAMES[level]})"
    if bumped:
        note += " — oldingi kod band edi"
    await callback.answer(note)


@router.callback_query(F.data.startswith("qi_pub:"))
async def quick_import_publish(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    did = callback.data.split(":", 1)[1]
    draft = QUICK_DRAFTS.get(did)
    if not draft:
        await callback.answer("⏱ Bu qoralama muddati tugagan. Videoni qayta forward qiling.", show_alert=True)
        return

    bumped = False
    if draft.get("saved_level") is None:
        if draft.get("saving"):
            await callback.answer("⏳ Saqlanmoqda, kuting...")
            return
        draft["saving"] = True
        try:
            code, bumped = await _commit_draft(callback.bot, draft, 0)
        except Exception as e:
            await callback.answer("⚠️ Saqlashda xato!", show_alert=True)
            await callback.message.answer(
                f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: <code>{escape(str(e)[:250])}</code>",
                parse_mode="HTML",
            )
            return
        finally:
            draft["saving"] = False
    else:
        code = draft["code"]

    await callback.answer("📢 Kanalga yuborilmoqda...")
    if hooks.announce_movie_photo:
        report = await hooks.announce_movie_photo(code)
    else:
        report = "⚠️ E'lon funksiyasi ulanmagan."

    if report.startswith("✅") or (report.startswith("⚠️") and "e'lon kanali qo'shilmagan" not in report.lower()):
        draft["announced"] = True

    try:
        new_kb = _draft_keyboard(draft)
        if bumped:
            new_cap = _draft_preview_caption(draft)
            if callback.message.photo:
                await callback.message.edit_caption(caption=new_cap, parse_mode="HTML", reply_markup=new_kb)
            else:
                await callback.message.edit_text(text=new_cap, parse_mode="HTML", reply_markup=new_kb)
        else:
            await callback.message.edit_reply_markup(reply_markup=new_kb)
    except Exception:
        pass

    await callback.message.answer(
        f"🔢 Kod: <code>{escape(code)}</code>\n{report}",
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("qi_alts:"))
async def quick_import_alts(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    did = callback.data.split(":", 1)[1]
    draft = QUICK_DRAFTS.get(did)
    if not draft:
        await callback.answer("⏱ Qoralama topilmadi.", show_alert=True)
        return
    alts = draft.get("candidates") or []
    rows = []
    for c in alts:
        yr = f" ({c['year']})" if c.get("year") else ""
        rt = f" ⭐{c['rating']}" if c.get("rating") else ""
        label = f"🎬 {c['title']}{yr}{rt}"[:60]
        rows.append([InlineKeyboardButton(text=label, callback_data=f"qi_pick:{did}:{c['id']}")])
    rows.append([InlineKeyboardButton(text="⬅️ Qaytish", callback_data=f"qi_back:{did}")])
    await callback.answer()
    await callback.message.answer(
        f"🔀 <b>#{escape(draft['code'])}</b> uchun mos filmni tanlang:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("qi_back:"))
async def quick_import_back(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data.startswith("qi_pick:"))
async def quick_import_pick(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    parts = callback.data.split(":")
    if len(parts) != 3:
        await callback.answer()
        return
    _, did, tid_raw = parts
    draft = QUICK_DRAFTS.get(did)
    if not draft or not tid_raw.isdigit():
        await callback.answer("⏱ Qoralama topilmadi.", show_alert=True)
        return
    await callback.answer("📥 Yuklanmoqda...")
    try:
        result = await fetch_tmdb_details(int(tid_raw), kind="movie")
    except Exception as e:
        await callback.message.answer(f"⚠️ TMDB xatosi: {escape(str(e)[:200])}", parse_mode="HTML")
        return
    if not result:
        await callback.message.answer("❌ Tanlangan film tafsilotlari topilmadi.")
        return

    poster_bytes = await _apply_tmdb_result_to_draft(callback.bot, draft, result)
    try:
        await callback.message.delete()
    except Exception:
        pass
    await _send_draft_card(callback.bot, callback.message.chat.id, draft, poster_bytes=poster_bytes)


@router.callback_query(F.data.startswith("qi_retry:"))
async def quick_import_retry_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        return
    did = callback.data.split(":", 1)[1]
    draft = QUICK_DRAFTS.get(did)
    if not draft:
        await callback.answer("⏱ Qoralama topilmadi.", show_alert=True)
        return
    await state.update_data(qi_draft_id=did)
    await state.set_state(QuickImport.waiting_query)
    await callback.answer()
    await callback.message.answer(
        f"🔎 <b>#{escape(draft['code'])}</b> uchun kino <b>nomini</b>, <b>TMDB ID</b> sini "
        "yoki <b>havolasini</b> yozing:\n<i>Bekor qilish: /restart</i>",
        parse_mode="HTML",
    )


@router.message(QuickImport.waiting_query)
async def quick_import_retry_receive(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    query = (message.text or "").strip()
    if query.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not query:
        await message.answer("⚠️ Kino nomini, TMDB ID sini yoki havolasini yozing.")
        return
    data = await state.get_data()
    did = data.get("qi_draft_id")
    draft = QUICK_DRAFTS.get(did)
    await state.clear()
    if not draft:
        await message.answer("⏱ Qoralama muddati tugagan. Videoni qayta forward qiling.")
        return

    wait_msg = await message.answer("🔎 TMDB dan qidirilmoqda...")
    candidates, result, used_q = await _search_tmdb_smart(query, query, None)
    if not result:
        await wait_msg.edit_text("❌ Topilmadi. Boshqa nom bilan qayta urinib ko'ring («🔎 Boshqa nom»).")
        return
    draft["candidates"] = candidates
    draft["detected_query"] = query
    poster_bytes = await _apply_tmdb_result_to_draft(message.bot, draft, result, used_q)
    try:
        await wait_msg.delete()
    except Exception:
        pass
    await _send_draft_card(message.bot, message.chat.id, draft, poster_bytes=poster_bytes)


@router.callback_query(F.data.startswith("qi_code:"))
async def quick_import_code_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        return
    did = callback.data.split(":", 1)[1]
    draft = QUICK_DRAFTS.get(did)
    if not draft:
        await callback.answer("⏱ Qoralama topilmadi.", show_alert=True)
        return
    await state.update_data(qi_draft_id=did)
    await state.set_state(QuickImport.waiting_code)
    await callback.answer()
    await callback.message.answer(
        f"✏️ Yangi kino kodini kiriting (hozirgi: <code>{escape(draft['code'])}</code>):\n"
        "<i>Bekor qilish: /restart</i>",
        parse_mode="HTML",
    )


@router.message(QuickImport.waiting_code)
async def quick_import_code_receive(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    raw = (message.text or "").strip()
    if raw.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not raw or not raw.isdigit():
        await message.answer("⚠️ Iltimos, faqat raqamli kino kodini kiriting (masalan: 1051).")
        return
    data = await state.get_data()
    did = data.get("qi_draft_id")
    draft = QUICK_DRAFTS.get(did)
    if not draft:
        await state.clear()
        await message.answer("⏱ Qoralama muddati tugagan.")
        return
    if raw != draft["code"] and _code_exists(raw):
        await message.answer(f"⚠️ <b>{raw}</b> kodi band. Boshqa kod kiriting:", parse_mode="HTML")
        return
    await state.clear()
    draft["code"] = raw
    await _send_draft_card(message.bot, message.chat.id, draft, poster_bytes=None)


@router.callback_query(F.data.startswith("qi_hd:"))
async def quick_import_hd_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    did = callback.data.split(":", 1)[1]
    draft = QUICK_DRAFTS.get(did)
    if not draft:
        await callback.answer("⏱ Qoralama topilmadi.", show_alert=True)
        return
    await state.update_data(qi_draft_id=did)
    await state.set_state(QuickImport.waiting_hd)
    await callback.answer()
    action = "almashtirish" if _has_hd(draft) else "biriktirish"
    await callback.message.answer(
        f"🎞 <b>#{escape(draft['code'])}</b> uchun <b>1080p</b> videoni forward qiling yoki yuboring ({action}):\n"
        "<i>Bekor qilish: /restart</i>",
        parse_mode="HTML",
    )


@router.message(QuickImport.waiting_hd, F.video)
async def quick_import_hd_receive(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    data = await state.get_data()
    did = data.get("qi_draft_id")
    draft = QUICK_DRAFTS.get(did)
    await state.clear()
    if not draft:
        await message.answer("⏱ Qoralama muddati tugagan. 1080p ni «🎞 1080p qo'shish» bo'limidan qo'shing.")
        return

    origin_chat_id, origin_msg_id = _origin_info(message)
    draft["source_hd_video_file_id"] = message.video.file_id
    draft["source_hd_origin_chat_id"] = origin_chat_id
    draft["source_hd_origin_msg_id"] = origin_msg_id
    draft["hd_video_file_id"] = None

    if draft.get("saved_level") is not None:
        cap_hd = format_storage_caption(
            draft["info"], draft["code"], hooks.bot_username,
            quality="1080p Full HD", max_len=1024,
        )
        try:
            hd_file_id = await _store_video_with_caption(
                message.bot,
                message.video.file_id,
                cap_hd,
                origin_chat_id=origin_chat_id,
                origin_msg_id=origin_msg_id,
            )
        except Exception as e:
            await message.answer(
                f"⚠️ 1080p videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: <code>{escape(str(e)[:250])}</code>",
                parse_mode="HTML",
            )
            return
        draft["hd_video_file_id"] = hd_file_id
        set_movie_hd(draft["code"], hd_file_id)
        await message.answer(
            f"✅ <b>#{escape(draft['code'])}</b> uchun <b>1080p</b> versiya kino ma'lumotlari bilan saqlandi!",
            parse_mode="HTML",
        )
        return

    await _send_draft_card(message.bot, message.chat.id, draft, poster_bytes=None)


@router.message(QuickImport.waiting_hd)
async def quick_import_hd_wrong(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    if message.text and message.text.strip().startswith("/restart"):
        await state.clear()
        await message.answer("🔄 1080p qo'shish bekor qilindi.")
        return
    await message.answer("⚠️ Iltimos, 1080p video fayl yuboring (bekor qilish: /restart).")


@router.callback_query(F.data.startswith("qi_cancel:"))
async def quick_import_cancel(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        return
    did = callback.data.split(":", 1)[1]
    draft = QUICK_DRAFTS.pop(did, None)
    await callback.answer("🗑 Bekor qilindi")
    try:
        if callback.message.photo:
            await callback.message.edit_caption(
                caption=f"🗑 Avto-import bekor qilindi (Kod: #{draft['code'] if draft else '?'})."
            )
        else:
            await callback.message.edit_text(
                f"🗑 Avto-import bekor qilindi (Kod: #{draft['code'] if draft else '?'})."
            )
    except Exception:
        pass
