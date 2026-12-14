"""Zamonaviy matn shablonlari va xabar yangilash yordamchilari."""

import time
from html import escape
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from config import TOKEN_EMOJI, TOKEN_NAME, TOKEN_VALUE_UZS
from db import (
    get_premium_info,
    get_tokens,
    get_referral_stats,
    get_user_profile_stats,
    get_last_watched,
    get_user_game_profile,
)
from services.hooks import hooks


def dashboard_text(user_id: int | None = None) -> str:
    extra = ""
    if user_id is not None:
        last = get_last_watched(user_id)
        if last:
            if last["kind"] == "series" and last["season"] > 0 and last["episode"] > 0:
                extra = (
                    f"\n▶️ <b>Davom ettirish:</b> {escape(last['title'])} "
                    f"({last['season']}-mavsum, {last['episode']}-qism)\n"
                )
            else:
                extra = f"\n▶️ <b>Oxirgi ko'rilgan:</b> {escape(last['title'])}\n"

    return (
        "🎬✨ <b>UZFILM</b> — Kino va O'yin Super-Platformasi\n\n"
        "🔢 Kino kodi (masalan: <code>1001</code>) yoki nomini yuboring, "
        "yoki 🎮 <b>Kino-O'yinlar</b>da token va unvon yig'ing!"
        f"{extra}\n"
        "Kerakli bo'limni tanlang 👇"
    )


def profile_text(user_id: int, full_name: str = "") -> str:
    info = get_premium_info(user_id)
    now = int(time.time())
    if info and info[0] > now:
        lbl = hooks.tier_label(info[1]) if hooks.tier_label else f"Tarif #{info[1]}"
        exp = hooks.fmt_time(info[0]) if hooks.fmt_time else str(info[0])
        prem_str = f"💎 <b>{lbl}</b> ({exp} gacha)"
    else:
        prem_str = "🆓 Oddiy (bepul)"

    balance = get_tokens(user_id)
    price_str = hooks.fmt_price(balance * TOKEN_VALUE_UZS) if hooks.fmt_price else f"{balance * TOKEN_VALUE_UZS} so'm"
    st = get_user_profile_stats(user_id)
    gp = get_user_game_profile(user_id)
    ref = get_referral_stats(user_id)
    name_line = f"👤 <b>{escape(full_name)}</b> • <code>{user_id}</code>\n" if full_name else f"🆔 <code>{user_id}</code>\n"
    xp_next = f"/{gp['next_xp']}" if gp["next_xp"] else " (MAX)"

    return (
        "👤 <b>Mening kabinetim</b>\n\n"
        f"{name_line}"
        f"Status: {prem_str}\n"
        f"Unvon: {gp['emoji']} <b>{gp['title']}</b> ({gp['xp']}{xp_next} XP)\n"
        f"{TOKEN_EMOJI} Balans: <b>{balance} {TOKEN_NAME}</b> (≈ {price_str})\n\n"
        "📊 <b>Faollik va O'yinlar:</b>\n"
        f"• 🎬 Ko'rilgan: <b>{st['watched']}</b> ta\n"
        f"• ❤️ Sevimlilar: <b>{st['favorites']}</b> ta\n"
        f"• ⭐ Baholangan: <b>{st['ratings']}</b> ta\n"
        f"• 🏆 O'yin g'alabalari: <b>{gp['wins']}</b> ta (⚔️ {gp['duels_played']} duel)\n"
        f"• 🔔 Kuzatilayotgan seriallar: <b>{st['subscriptions']}</b> ta\n"
        f"• 👥 Tasdiqlangan takliflar: <b>{ref['confirmed']}</b> ta"
    )


async def edit_or_send(target, text: str, kb: InlineKeyboardMarkup):
    if isinstance(target, CallbackQuery):
        try:
            await target.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            await target.message.answer(text, parse_mode="HTML", reply_markup=kb)
        await target.answer()
    else:
        await target.answer(text, parse_mode="HTML", reply_markup=kb)
