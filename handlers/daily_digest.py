"""Admin panel: har kungi ertalabgi (08:00) AI kun ma'lumoti + kinotavsiya boshqaruvi."""

from html import escape

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.state import default_state
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from config import (
    ADMIN_IDS,
    DAILY_DIGEST_ENABLED,
    DAILY_DIGEST_HOUR,
    DAILY_DIGEST_MINUTE,
)
from db import (
    has_daily_digest_sent,
    is_daily_digest_enabled,
    list_announce_channels,
    set_daily_digest_enabled,
)
from services.ai_assistant import is_ai_configured
from services.daily_digest import format_uz_date, uz_now
from services.hooks import hooks

router = Router(name="daily_digest")

BTN_DAILY_DIGEST = "🌅 Kunlik tavsiya"


def _is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def _panel_text() -> str:
    now = uz_now()
    day_key = now.strftime("%Y-%m-%d")
    enabled = is_daily_digest_enabled(DAILY_DIGEST_ENABLED)
    sent_today = has_daily_digest_sent(day_key)
    ai_ok = is_ai_configured()
    ch_count = len(list_announce_channels())

    status_line = "🟢 <b>Yoqilgan</b>" if enabled else "🔴 <b>O'chirilgan</b>"
    today_line = "✅ Bugun yuborilgan" if sent_today else "⏳ Bugun hali yuborilmagan"
    ai_line = "🟢 Ulangan" if ai_ok else "🔴 <code>GEMINI_API_KEY</code> ulanmagan"
    time_str = f"{DAILY_DIGEST_HOUR:02d}:{DAILY_DIGEST_MINUTE:02d}"

    return (
        "🌅 <b>Kunlik AI Kinotavsiya</b>\n\n"
        f"📅 Bugun: <b>{escape(format_uz_date(now))}</b>\n"
        f"⚙️ Holat: {status_line}\n"
        f"⏰ Vaqt: har kuni <b>{time_str}</b> (Toshkent)\n"
        f"📬 Bugungi holat: {today_line}\n"
        f"📡 E'lon kanallari: <b>{ch_count}</b> ta\n"
        f"🤖 Gemini AI: {ai_line}\n\n"
        "<i>Har kuni ertalab Gemini bugun qanday kunligini tekshiradi. "
        "Agar muhim bayram/maxsus kun bo'lsa — kun ma'lumoti + mos kinotavsiya, "
        "oddiy kun bo'lsa — faqat kinotavsiyani barcha obunachilar va kanalga yuboradi.</i>"
    )


def _panel_kb() -> InlineKeyboardMarkup:
    enabled = is_daily_digest_enabled(DAILY_DIGEST_ENABLED)
    toggle_text = "🔴 O'chirish" if enabled else "🟢 Yoqish"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=toggle_text, callback_data="dd_toggle")],
        [InlineKeyboardButton(text="👁 Sinov (menga ko'rsat)", callback_data="dd_preview")],
        [InlineKeyboardButton(text="🚀 Hozir hammaga yuborish", callback_data="dd_send_ask")],
    ])


def _format_send_report(res: dict, is_preview: bool = False) -> str:
    if not res or not res.get("ok"):
        return f"⚠️ Xato: {escape((res or {}).get('error') or 'Yuborib bo‘lmadi.')}"
    kind_note = "🎉 Maxsus kun + kinotavsiya" if res.get("is_special_day") else "🎬 Oddiy kun — faqat kinotavsiya"
    search_note = " (Google qidiruv)" if res.get("used_search") else ""
    if is_preview:
        return (
            f"👁 <b>Sinov yuborildi!</b>\n"
            f"Tur: {kind_note}{search_note}\n"
            f"Tanlangan kod: <code>{escape(str(res.get('code') or ''))}</code>"
        )
    return (
        f"✅ <b>Kunlik tavsiya yuborildi!</b>\n\n"
        f"Tur: {kind_note}{search_note}\n"
        f"Kod: <code>{escape(str(res.get('code') or ''))}</code>\n"
        f"👤 Obunachilar: <b>{res.get('sent_users', 0)}</b> yuborildi, "
        f"<b>{res.get('failed_users', 0)}</b> xato\n"
        f"📡 Kanallar: <b>{res.get('sent_channels', 0)}</b> ta"
    )


@router.message(Command("kunlik"), F.chat.type == "private")
@router.message(F.text == BTN_DAILY_DIGEST, F.chat.type == "private", default_state)
async def cmd_daily_digest(message: Message):
    if not _is_admin(message.from_user.id):
        return
    await message.answer(_panel_text(), parse_mode="HTML", reply_markup=_panel_kb())


@router.callback_query(F.data == "dd_toggle")
async def dd_toggle(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    new_state = not is_daily_digest_enabled(DAILY_DIGEST_ENABLED)
    set_daily_digest_enabled(new_state)
    try:
        await callback.message.edit_text(_panel_text(), parse_mode="HTML", reply_markup=_panel_kb())
    except Exception:
        pass
    await callback.answer("🟢 Yoqildi" if new_state else "🔴 O'chirildi")


@router.callback_query(F.data == "dd_preview")
async def dd_preview(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    if not hooks.send_daily_digest:
        await callback.answer("⚠️ Funksiya ulanmagan.", show_alert=True)
        return
    await callback.answer("🤖 Gemini tayyorlamoqda...")
    wait_msg = await callback.message.answer("⏳ <b>Bugungi kun ma'lumoti va kinotavsiya tayyorlanmoqda...</b>", parse_mode="HTML")
    res = await hooks.send_daily_digest(preview_chat_id=callback.from_user.id, force=True)
    await wait_msg.edit_text(_format_send_report(res, is_preview=True), parse_mode="HTML")


@router.callback_query(F.data == "dd_send_ask")
async def dd_send_ask(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Ha, yuborish", callback_data="dd_send_confirm"),
            InlineKeyboardButton(text="❌ Bekor qilish", callback_data="dd_back"),
        ]
    ])
    try:
        await callback.message.edit_text(
            "🚀 <b>Bugungi kunlik AI tavsiyani HOZIR barcha obunachilar va kanallarga yuboraymi?</b>",
            parse_mode="HTML",
            reply_markup=kb,
        )
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data == "dd_back")
async def dd_back(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer()
        return
    try:
        await callback.message.edit_text(_panel_text(), parse_mode="HTML", reply_markup=_panel_kb())
    except Exception:
        pass
    await callback.answer()


@router.callback_query(F.data == "dd_send_confirm")
async def dd_send_confirm(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Faqat admin uchun.", show_alert=True)
        return
    if not hooks.send_daily_digest:
        await callback.answer("⚠️ Funksiya ulanmagan.", show_alert=True)
        return
    await callback.answer("📤 Yuborilmoqda...")
    wait_msg = await callback.message.edit_text(
        "📤 <b>Gemini tavsiya tayyorlab, kanal va obunachilarga yubormoqda...</b>",
        parse_mode="HTML",
    )
    res = await hooks.send_daily_digest(force=True)
    await wait_msg.edit_text(_format_send_report(res, is_preview=False), parse_mode="HTML", reply_markup=_panel_kb())
