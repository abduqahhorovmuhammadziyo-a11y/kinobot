"""Promokodlar (admin va obunachi) hamda do'stga Premium sovg'a qilish handlerlari."""

import secrets
from html import escape
from aiogram import Router, F
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS, PREMIUM_PLANS, PROMO_DISCOUNT_CHOICES, TOKEN_EMOJI, TOKEN_NAME
from db import (
    get_tokens,
    create_promo_code,
    list_promo_codes,
    delete_promo_code,
    redeem_promo_code,
    gift_tokens_as_premium,
    calc_discounted_price,
)
from services.hooks import hooks
from services.ui import edit_or_send

router = Router(name="premium_extras")

BTN_PROMO_ADMIN = "🎟 Promokodlar"
BTN_PROMO_ADD_ADMIN = "➕ Promokod qo'shish"


class PromoRedeem(StatesGroup):
    waiting_code = State()


class AdminPromoCreate(StatesGroup):
    waiting_spec = State()
    waiting_discount_code = State()
    waiting_discount_limit = State()


class GiftPremium(StatesGroup):
    waiting_recipient = State()


def _fmt_dt(ts: int | None) -> str:
    if not ts:
        return ""
    return hooks.fmt_time(ts) if hooks.fmt_time else str(ts)


def _fmt_sum(val: int) -> str:
    return hooks.fmt_price(val) if hooks.fmt_price else f"{val} so'm"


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
    pct = int(res.get("discount_percent") or 0)
    if pct > 0:
        parts.append(f"🔥 Sizga <b>{pct}% chegirma</b> berildi! Keyingi Premium xaridingizda avtomatik qo'llaniladi:\n")
        for days, plan in PREMIUM_PLANS.items():
            d_price = calc_discounted_price(plan["price"], pct, minimum=100)
            d_stars = calc_discounted_price(plan["stars"], pct, minimum=1)
            d_tok = calc_discounted_price(plan["tokens"], pct, minimum=1)
            parts.append(
                f"{plan['emoji']} <b>{days} kun</b>: "
                f"<s>{_fmt_sum(plan['price'])}</s> → <b>{_fmt_sum(d_price)}</b> "
                f"({d_stars} ⭐ / {d_tok} {TOKEN_EMOJI})"
            )
    if res["days"]:
        parts.append(f"💎 <b>+{res['days']} kun Premium</b> qo'shildi (gacha: <b>{_fmt_dt(res['expires_at'])}</b>)")
    if res["tokens"]:
        parts.append(f"{TOKEN_EMOJI} <b>+{res['tokens']} {TOKEN_NAME}</b> (balans: <b>{res['balance']} {TOKEN_EMOJI}</b>)")
    rows = []
    if pct > 0:
        rows.append([InlineKeyboardButton(text=f"💎 {pct}% chegirma bilan olish", callback_data="buy_premium")])
    rows.append([InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")])
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")])
    await edit_or_send(target, "\n".join(parts), InlineKeyboardMarkup(inline_keyboard=rows))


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
        "🎟 <b>Promokod kiritish</b>\n\nPromokodingizni yozib yuboring (masalan: <code>AKSIYA50</code>):",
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
def _promo_add_type_keyboard() -> InlineKeyboardMarkup:
    pct_row = [
        InlineKeyboardButton(text=f"🔥 {pct}% chegirma", callback_data=f"promo_add_pct:{pct}")
        for pct in PROMO_DISCOUNT_CHOICES
    ]
    return InlineKeyboardMarkup(inline_keyboard=[
        pct_row,
        [InlineKeyboardButton(text="💎 Kun / Token bonus (eski format)", callback_data="promo_admin_add_bonus")],
        [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="promo_admin_list")],
    ])


def _admin_promos_view() -> tuple[str, InlineKeyboardMarkup]:
    promos = list_promo_codes(20)
    rows = [
        [InlineKeyboardButton(text=f"🔥 {pct}%", callback_data=f"promo_add_pct:{pct}") for pct in PROMO_DISCOUNT_CHOICES],
        [InlineKeyboardButton(text="➕ Yangi promokod qo'shish", callback_data="promo_admin_add")],
    ]
    if not promos:
        text = (
            "🎟 <b>Promokodlar boshqaruvi</b>\n\n"
            "Hozircha promokodlar yo'q.\n"
            "Yuqoridagi tugmalar orqali <b>30%</b>, <b>50%</b>, <b>70%</b> chegirmali "
            "yoki bonusli promokod yarating 👇"
        )
        return text, InlineKeyboardMarkup(inline_keyboard=rows)

    lines = []
    for p in promos:
        rewards = []
        if p.get("discount_percent"):
            rewards.append(f"🔥 {p['discount_percent']}% chegirma")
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
    text = (
        "🎟 <b>Promokodlar boshqaruvi</b>\n\n"
        + "\n".join(lines)
        + "\n\n<i>Tezkor chegirmali promokod qo'shish uchun yuqoridagi 30% / 50% / 70% tugmasini bosing.</i>"
    )
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(F.text.in_({BTN_PROMO_ADMIN, BTN_PROMO_ADD_ADMIN}), F.chat.type == "private", default_state)
@router.message(Command("addpromo"), F.chat.type == "private", default_state)
async def admin_promo_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    if message.text == BTN_PROMO_ADD_ADMIN:
        await message.answer(
            "➕ <b>Promokod qo'shish</b>\n\n"
            "Chegirma foizini tanlang (30%, 50% yoki 70%) yoki kun/token bonus promokodini yarating:",
            parse_mode="HTML",
            reply_markup=_promo_add_type_keyboard(),
        )
        return
    text, kb = _admin_promos_view()
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "promo_admin_list")
async def admin_promo_list_callback(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await state.clear()
    text, kb = _admin_promos_view()
    await edit_or_send(callback, text, kb)


@router.callback_query(F.data == "promo_admin_add")
async def admin_promo_add_menu(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await edit_or_send(
        callback,
        "➕ <b>Promokod qo'shish</b>\n\n"
        "Chegirma foizini tanlang (<b>30%</b>, <b>50%</b> yoki <b>70%</b>) "
        "yoki kun/token bonusli promokod yarating:",
        _promo_add_type_keyboard(),
    )


@router.callback_query(F.data.startswith("promo_add_pct:"))
async def admin_promo_discount_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    try:
        pct = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    if pct not in PROMO_DISCOUNT_CHOICES:
        await callback.answer("❌ Faqat 30%, 50% yoki 70%.", show_alert=True)
        return
    auto_code = f"UZ{pct}{secrets.token_hex(2).upper()}"
    await state.update_data(promo_pct=pct, promo_auto_code=auto_code)
    await state.set_state(AdminPromoCreate.waiting_discount_code)
    await callback.answer()
    await callback.message.answer(
        f"🔥 <b>{pct}% chegirmali promokod</b>\n\n"
        f"1/2 — Promokod nomini yozib yuboring (masalan: <code>AKSIYA{pct}</code>) "
        f"yoki tayyor kodni tanlang:\n"
        f"<i>Bekor qilish: /restart</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"🎲 Avto kod: {auto_code}", callback_data=f"promo_use_auto:{auto_code}")],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="promo_admin_list")],
        ]),
    )


@router.callback_query(F.data.startswith("promo_use_auto:"), AdminPromoCreate.waiting_discount_code)
async def admin_promo_use_auto_code(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    code = callback.data.split(":", 1)[1]
    data = await state.get_data()
    pct = data.get("promo_pct", 30)
    await state.update_data(promo_code=code)
    await state.set_state(AdminPromoCreate.waiting_discount_limit)
    await callback.answer()
    await callback.message.answer(
        f"✅ Kod: <code>{escape(code)}</code> ({pct}% chegirma)\n\n"
        "2/2 — Nechta odam ishlata olsin? Son yozing yoki tugmadan tanlang:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="1 ta", callback_data="promo_lim:1"),
                InlineKeyboardButton(text="10 ta", callback_data="promo_lim:10"),
                InlineKeyboardButton(text="50 ta", callback_data="promo_lim:50"),
                InlineKeyboardButton(text="100 ta", callback_data="promo_lim:100"),
            ],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="promo_admin_list")],
        ]),
    )


@router.message(AdminPromoCreate.waiting_discount_code)
async def admin_promo_discount_code(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    txt = (message.text or "").strip()
    if txt.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    from database.premium import normalize_promo_code
    code = normalize_promo_code(txt)
    if len(code) < 3:
        await message.answer("⚠️ Promokod kamida 3 ta harf/raqamdan iborat bo'lsin (yoki /restart).")
        return
    data = await state.get_data()
    pct = data.get("promo_pct", 30)
    await state.update_data(promo_code=code)
    await state.set_state(AdminPromoCreate.waiting_discount_limit)
    await message.answer(
        f"✅ Kod: <code>{escape(code)}</code> ({pct}% chegirma)\n\n"
        "2/2 — Nechta odam ishlata olsin? Son yozing yoki tugmadan tanlang:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="1 ta", callback_data="promo_lim:1"),
                InlineKeyboardButton(text="10 ta", callback_data="promo_lim:10"),
                InlineKeyboardButton(text="50 ta", callback_data="promo_lim:50"),
                InlineKeyboardButton(text="100 ta", callback_data="promo_lim:100"),
            ],
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="promo_admin_list")],
        ]),
    )


def _save_discount_promo_summary(code: str, pct: int, max_uses: int) -> tuple[str, InlineKeyboardMarkup]:
    saved = create_promo_code(code, days=0, tokens=0, max_uses=max_uses, discount_percent=pct)
    text, kb = _admin_promos_view()
    msg = (
        f"✅ <b>Chegirmali promokod yaratildi!</b>\n"
        f"🎟 Kod: <code>{escape(saved)}</code>\n"
        f"🔥 Chegirma: <b>{pct}%</b>\n"
        f"👥 Limit: <b>{max_uses}</b> ta odam\n\n"
        f"{text}"
    )
    return msg, kb


@router.callback_query(F.data.startswith("promo_lim:"), AdminPromoCreate.waiting_discount_limit)
async def admin_promo_discount_limit_btn(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    try:
        max_uses = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer()
        return
    data = await state.get_data()
    await state.clear()
    msg, kb = _save_discount_promo_summary(data["promo_code"], int(data["promo_pct"]), max_uses)
    await callback.answer("✅ Yaratildi!")
    await edit_or_send(callback, msg, kb)


@router.message(AdminPromoCreate.waiting_discount_limit)
async def admin_promo_discount_limit_text(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    txt = (message.text or "").strip()
    if txt.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if not txt.isdigit() or int(txt) <= 0:
        await message.answer("⚠️ 1 dan katta butun son kiriting (masalan: 50) yoki /restart.")
        return
    data = await state.get_data()
    await state.clear()
    msg, kb = _save_discount_promo_summary(data["promo_code"], int(data["promo_pct"]), int(txt))
    await message.answer(msg, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "promo_admin_add_bonus")
async def admin_promo_add_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(AdminPromoCreate.waiting_spec)
    await callback.answer()
    await callback.message.answer(
        "➕ <b>Yangi bonus promokod yaratish</b>\n\n"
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
