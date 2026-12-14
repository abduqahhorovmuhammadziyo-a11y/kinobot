"""Promokodlar (admin va obunachi) hamda do'stga Premium sovg'a qilish handlerlari."""

from html import escape
from aiogram import Router, F
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS, PREMIUM_PLANS, TOKEN_EMOJI, TOKEN_NAME
from db import (
    get_tokens,
    create_promo_code,
    list_promo_codes,
    delete_promo_code,
    redeem_promo_code,
    gift_tokens_as_premium,
)
from services.hooks import hooks
from services.ui import edit_or_send

router = Router(name="premium_extras")

BTN_PROMO_ADMIN = "🎟 Promokodlar"


class PromoRedeem(StatesGroup):
    waiting_code = State()


class AdminPromoCreate(StatesGroup):
    waiting_spec = State()


class GiftPremium(StatesGroup):
    waiting_recipient = State()


def _fmt_dt(ts: int | None) -> str:
    if not ts:
        return ""
    return hooks.fmt_time(ts) if hooks.fmt_time else str(ts)


async def _apply_promo_reply(target, user_id: int, raw_code: str):
    res = redeem_promo_code(user_id, raw_code)
    if not res["ok"]:
        msgs = {
            "not_found": "❌ Bunday promokod topilmadi.",
            "expired": "⌛ Bu promokodning amal qilish muddati tugagan.",
            "exhausted": "😔 Bu promokod limiti tugagan.",
            "already_used": "ℹ️ Siz bu promokoddan allaqachon foydalangansiz.",
        }
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💎 Premium", callback_data="buy_premium")],
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ])
        await edit_or_send(target, msgs.get(res["reason"], "❌ Promokod ishlamadi."), kb)
        return

    parts = [f"🎉 <b>Promokod faollashtirildi:</b> <code>{escape(res['code'])}</code>\n"]
    if res["days"]:
        parts.append(f"💎 <b>+{res['days']} kun Premium</b> qo'shildi (gacha: <b>{_fmt_dt(res['expires_at'])}</b>)")
    if res["tokens"]:
        parts.append(f"{TOKEN_EMOJI} <b>+{res['tokens']} {TOKEN_NAME}</b> (balans: <b>{res['balance']} {TOKEN_EMOJI}</b>)")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
        [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
    ])
    await edit_or_send(target, "\n".join(parts), kb)


# ============ FOYDALANUVCHI: PROMOKOD ============
@router.message(Command("promo"), F.chat.type == "private")
async def promo_command(message: Message, command: CommandObject, state: FSMContext):
    arg = (command.args or "").strip()
    if arg:
        await state.clear()
        await _apply_promo_reply(message, message.from_user.id, arg)
        return
    await state.set_state(PromoRedeem.waiting_code)
    await message.answer(
        "🎟 <b>Promokod kiritish</b>\n\nPromokodingizni yozib yuboring (masalan: <code>UZFILM7</code>):",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )


@router.callback_query(F.data == "promo_enter")
async def promo_enter_callback(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PromoRedeem.waiting_code)
    await callback.answer()
    await callback.message.answer(
        "🎟 <b>Promokod kiritish</b>\n\nPromokodingizni yozib yuboring:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )


@router.message(PromoRedeem.waiting_code)
async def promo_receive_code(message: Message, state: FSMContext):
    if not message.text or message.text.startswith("/"):
        await message.answer(
            "⚠️ Iltimos, promokodni matn shaklida yuboring.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
            ]),
        )
        return
    await state.clear()
    await _apply_promo_reply(message, message.from_user.id, message.text)


# ============ ADMIN: PROMOKODLAR BOSHQARUVI ============
def _admin_promos_view() -> tuple[str, InlineKeyboardMarkup]:
    promos = list_promo_codes(15)
    if not promos:
        text = "🎟 <b>Promokodlar</b>\n\nHozircha promokodlar yo'q."
        rows = [[InlineKeyboardButton(text="➕ Yangi promokod", callback_data="promo_admin_add")]]
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    lines = []
    rows = [[InlineKeyboardButton(text="➕ Yangi promokod", callback_data="promo_admin_add")]]
    for p in promos:
        rewards = []
        if p["days"]:
            rewards.append(f"{p['days']} kun VIP")
        if p["tokens"]:
            rewards.append(f"{p['tokens']} {TOKEN_EMOJI}")
        lines.append(
            f"• <code>{escape(p['code'])}</code> — {' + '.join(rewards)} "
            f"({p['used_count']}/{p['max_uses']})"
        )
        rows.append([InlineKeyboardButton(
            text=f"🗑 O'chirish: {p['code']}",
            callback_data=f"promo_admin_del:{p['code']}",
        )])
    text = "🎟 <b>Promokodlar boshqaruvi</b>\n\n" + "\n".join(lines)
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(F.text == BTN_PROMO_ADMIN, default_state)
@router.message(Command("addpromo"), default_state)
async def admin_promo_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    text, kb = _admin_promos_view()
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "promo_admin_add")
async def admin_promo_add_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(AdminPromoCreate.waiting_spec)
    await callback.answer()
    await callback.message.answer(
        "➕ <b>Yangi promokod yaratish</b>\n\n"
        "Quyidagi formatda bitta xabar yuboring:\n"
        "<code>KOD KUNLAR TOKENLAR LIMIT</code>\n\n"
        "Misollar:\n"
        "• <code>VIP7 7 0 50</code> — 50 ta odamga 7 kun Premium\n"
        "• <code>BONUS 0 3 100</code> — 100 ta odamga 3 ta token\n"
        "Bekor qilish: /restart",
        parse_mode="HTML",
    )


@router.message(AdminPromoCreate.waiting_spec)
async def admin_promo_add_save(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    txt = (message.text or "").strip()
    if txt.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    parts = txt.split()
    if len(parts) != 4 or not all(p.isdigit() for p in parts[1:]):
        await message.answer("⚠️ Format xato. Misol: <code>VIP7 7 0 50</code>", parse_mode="HTML")
        return
    code, days, tokens, max_uses = parts[0], int(parts[1]), int(parts[2]), int(parts[3])
    saved = create_promo_code(code, days=days, tokens=tokens, max_uses=max_uses)
    if not saved:
        await message.answer("⚠️ Kamida kun yoki token > 0 va limit > 0 bo'lishi kerak.")
        return
    await state.clear()
    text, kb = _admin_promos_view()
    await message.answer(f"✅ Promokod yaratildi: <code>{escape(saved)}</code>\n\n{text}", parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("promo_admin_del:"))
async def admin_promo_delete(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    code = callback.data.split(":", 1)[1]
    delete_promo_code(code)
    await callback.answer("🗑 O'chirildi")
    text, kb = _admin_promos_view()
    await edit_or_send(callback, text, kb)


# ============ DO'STGA PREMIUM SOVG'A QILISH ============
@router.callback_query(F.data == "gift_menu")
async def gift_menu_callback(callback: CallbackQuery):
    balance = get_tokens(callback.from_user.id)
    rows = []
    for days, plan in PREMIUM_PLANS.items():
        cost = plan["tokens"]
        mark = "✅" if balance >= cost else "🔒"
        rows.append([InlineKeyboardButton(
            text=f"{mark} {plan['emoji']} {days} kunlik sovg'a — {cost} {TOKEN_EMOJI}",
            callback_data=f"gift_plan:{days}",
        )])
    rows.append([
        InlineKeyboardButton(text=f"{TOKEN_EMOJI} Hamyonim", callback_data="wallet_open"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"),
    ])
    await edit_or_send(
        callback,
        "🎁 <b>Do'stga Premium Sovg'a Qilish</b>\n\n"
        f"Sizning balansingiz: <b>{balance} {TOKEN_EMOJI}</b>\n\n"
        "Do'stingizga necha kunlik 💎 Premium sovg'a qilmoqchisiz?",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("gift_plan:"))
async def gift_plan_callback(callback: CallbackQuery, state: FSMContext):
    days = int(callback.data.split(":", 1)[1])
    plan = PREMIUM_PLANS.get(days)
    if not plan:
        await callback.answer()
        return
    cost = plan["tokens"]
    balance = get_tokens(callback.from_user.id)
    if balance < cost:
        await callback.answer(
            f"🔒 Token yetarli emas (kerak: {cost} {TOKEN_EMOJI}, sizda: {balance} {TOKEN_EMOJI}).",
            show_alert=True,
        )
        return
    await state.update_data(gift_days=days, gift_cost=cost)
    await state.set_state(GiftPremium.waiting_recipient)
    await callback.answer()
    await callback.message.answer(
        f"🎁 <b>{days} kunlik Premium sovg'a ({cost} {TOKEN_EMOJI})</b>\n\n"
        "Do'stingizning Telegram <b>ID raqamini</b> yuboring "
        "(yoki do'stingizning biror xabarini shu yerga forward qiling):",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )


@router.message(GiftPremium.waiting_recipient)
async def gift_recipient_receive(message: Message, state: FSMContext):
    recipient_id = None
    if message.forward_from:
        recipient_id = message.forward_from.id
    elif message.text and message.text.strip().isdigit():
        recipient_id = int(message.text.strip())

    if not recipient_id:
        await message.answer(
            "⚠️ Do'stingizning ID raqamini kiriting yoki uning xabarini forward qiling.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
            ]),
        )
        return

    data = await state.get_data()
    days, cost = data["gift_days"], data["gift_cost"]
    res = gift_tokens_as_premium(message.from_user.id, recipient_id, cost, days)
    if not res["ok"]:
        await state.clear()
        if res["reason"] == "self":
            await message.answer("⚠️ O'zingizga sovg'a qilib bo'lmaydi. Hamyondan oddiy sotib olishingiz mumkin.")
        else:
            await message.answer(f"🔒 Token yetarli emas (kerak: {cost} {TOKEN_EMOJI}).")
        return

    await state.clear()
    notified = ""
    try:
        sender_name = escape(message.from_user.full_name)
        await message.bot.send_message(
            recipient_id,
            f"🎁 <b>Sizga sovg'a keldi!</b>\n\n"
            f"👤 <b>{sender_name}</b> sizga <b>{days} kunlik 💎 UZFILM PREMIUM</b> sovg'a qildi!\n"
            f"📅 Faol: <b>{_fmt_dt(res['expires_at'])}</b> gacha.\n\n"
            "Endi barcha kinolar, 1080p, uzatish va cheksiz o'yinlar siz uchun ochiq!",
            parse_mode="HTML",
        )
    except Exception:
        notified = "\n<i>(Do'stingizga bot xabari bormadi — u botni hali /start qilmagan bo'lishi mumkin, lekin Premium yoqildi.)</i>"

    await message.answer(
        f"✅ <b>Sovg'a yuborildi!</b>\n\n"
        f"🆔 Qabul qiluvchi: <code>{recipient_id}</code>\n"
        f"💎 Muddat: <b>{days} kun</b> ({_fmt_dt(res['expires_at'])} gacha)\n"
        f"Qolgan balans: <b>{res['balance']} {TOKEN_EMOJI}</b>{notified}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
        ]),
    )
