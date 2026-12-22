"""Kino viktorina ("Kadrdan kinoni top"), qisqa sharhlar va admin viktorina boshqaruvi."""

from html import escape
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import (
    ADMIN_IDS,
    TOKEN_EMOJI,
    TOKEN_NAME,
    FREE_DAILY_QUIZ_LIMIT,
    QUIZ_DAILY_TOKEN_LIMIT,
    PREMIUM_TOKEN_MULTIPLIER,
    DAILY_GAME_TOKEN_CAP,
    XP_PER_CORRECT,
)
from db import (
    add_quiz_question,
    count_active_quizzes,
    get_next_quiz_for_user,
    submit_quiz_answer,
    get_user_quiz_stats,
    get_quiz_leaderboard,
    get_movie,
    get_series,
    save_review,
    get_reviews,
    get_premium_tier,
    get_daily_usage,
    consume_daily_limit,
    add_xp,
)
from handlers.games import _limit_reached_markup, _limit_reached_text
from services.ui import edit_or_send

router = Router(name="quiz")

BTN_QUIZ_ADMIN = "🎮 Viktorina"
QUIZ_REWARD_TOKENS = 1
STREAK_BONUS_TOKENS = 2


class AddQuiz(StatesGroup):
    waiting_prompt = State()
    waiting_options = State()
    waiting_correct = State()
    waiting_code = State()


class AddReview(StatesGroup):
    waiting_text = State()


def _quiz_options_keyboard(qid: int, options: list[str]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{idx + 1}. {opt}"[:60], callback_data=f"quiz_ans:{qid}:{idx}")]
        for idx, opt in enumerate(options)
    ]
    rows.append([
        InlineKeyboardButton(text="🏆 Reyting", callback_data="quiz_top"),
        InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _send_quiz_screen(target, user_id: int):
    tier = get_premium_tier(user_id)
    if tier == 0:
        used = get_daily_usage(user_id, "quiz")
        if used >= FREE_DAILY_QUIZ_LIMIT:
            await edit_or_send(target, _limit_reached_text(used), _limit_reached_markup())
            return

    st = get_user_quiz_stats(user_id)
    q = get_next_quiz_for_user(user_id)
    if not q:
        text = (
            "🎮 <b>Kino-Viktorina</b>\n\n"
            "👏 Ajoyib! Siz hozircha barcha mavjud savollarga javob berdingiz.\n\n"
            f"🔥 Joriy streak: <b>{st['streak']}</b> kun (eng yaxshisi: {st['best_streak']})\n"
            f"✅ To'g'ri javoblar: <b>{st['total_correct']} / {st['total_played']}</b>\n\n"
            "Yangi kadr va savollar tez orada qo'shiladi! Boshqa o'yinlarni sinab ko'ring 👇"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎭 Emojidan Top", callback_data="emoji_play")],
            [InlineKeyboardButton(text="⚔️ 1v1 Duel", callback_data="duel_menu")],
            [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
        ])
        await edit_or_send(target, text, kb)
        return

    reward = QUIZ_REWARD_TOKENS * (PREMIUM_TOKEN_MULTIPLIER if tier > 0 else 1)
    header = (
        f"🎮 <b>Kadrdan / Iqtibosdan Kinoni Top!</b>\n"
        f"🔥 Streak: <b>{st['streak']}</b> kun • To'g'ri javob: <b>+{reward} {TOKEN_EMOJI}</b> • <b>+{XP_PER_CORRECT} XP</b>\n\n"
        f"{q['question_text']}"
    )
    kb = _quiz_options_keyboard(q["id"], q["options"])
    if q.get("photo_file_id"):
        msg_target = target.message if isinstance(target, CallbackQuery) else target
        await msg_target.answer_photo(
            photo=q["photo_file_id"],
            caption=header[:1024],
            parse_mode="HTML",
            reply_markup=kb,
        )
        if isinstance(target, CallbackQuery):
            await target.answer()
    else:
        await edit_or_send(target, header, kb)


@router.message(Command("quiz"), F.chat.type == "private")
async def quiz_command(message: Message):
    await _send_quiz_screen(message, message.from_user.id)


@router.callback_query(F.data == "quiz_play")
async def quiz_play_callback(callback: CallbackQuery):
    await _send_quiz_screen(callback, callback.from_user.id)


@router.callback_query(F.data.startswith("quiz_ans:"))
async def quiz_answer_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    _, qid_str, idx_str = callback.data.split(":", 2)
    tier = get_premium_tier(uid)
    if tier == 0:
        allowed, used = consume_daily_limit(uid, "quiz", FREE_DAILY_QUIZ_LIMIT)
        if not allowed:
            await edit_or_send(callback, _limit_reached_text(used), _limit_reached_markup())
            return

    reward = QUIZ_REWARD_TOKENS * (PREMIUM_TOKEN_MULTIPLIER if tier > 0 else 1)
    res = submit_quiz_answer(
        uid, int(qid_str), int(idx_str),
        reward_tokens=reward, streak_bonus=STREAK_BONUS_TOKENS,
        daily_source_limit=QUIZ_DAILY_TOKEN_LIMIT,
        daily_token_cap=DAILY_GAME_TOKEN_CAP,
    )
    if res is None:
        await callback.answer("ℹ️ Siz bu savolga allaqachon javob bergansiz.", show_alert=True)
        return

    xp_gain = XP_PER_CORRECT if res["is_correct"] else 3
    add_xp(uid, xp_gain, win_delta=1 if res["is_correct"] else 0)

    if res["is_correct"]:
        if res["tokens_earned"] > 0:
            verdict = (
                f"✅ <b>To'g'ri javob!</b>\n"
                f"{TOKEN_EMOJI} <b>+{res['tokens_earned']} {TOKEN_NAME}</b> va ⚡ <b>+{xp_gain} XP</b> berildi!"
            )
        else:
            verdict = (
                f"✅ <b>To'g'ri javob!</b>\n"
                f"⚡ <b>+{xp_gain} XP</b> berildi! "
                f"(Kunlik savol token limiti tugagan: {QUIZ_DAILY_TOKEN_LIMIT}/{QUIZ_DAILY_TOKEN_LIMIT} {TOKEN_EMOJI})"
            )
        if res["bonus_earned"]:
            verdict += f"\n🎉 <b>{res['streak']}-kunlik streak bonusi: +{res['bonus_earned']} {TOKEN_EMOJI}!</b>"
    else:
        verdict = f"❌ <b>Noto'g'ri.</b>\nTo'g'ri javob: <b>{escape(res['correct_answer'])}</b>"

    body = (
        f"{verdict}\n\n"
        f"🔥 Streak: <b>{res['streak']}</b> kun (rekord: {res['best_streak']})\n"
        f"📊 Natija: <b>{res['total_correct']} / {res['total_played']}</b>"
    )
    rows = []
    if res.get("movie_code"):
        rows.append([InlineKeyboardButton(text="🎬 Shu kinoni ko'rish", callback_data=f"pick:{res['movie_code']}")])
    rows.append([
        InlineKeyboardButton(text="➡️ Keyingi savol", callback_data="quiz_play"),
        InlineKeyboardButton(text="🏆 Reyting", callback_data="quiz_top"),
    ])
    rows.append([
        InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"),
    ])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)

    await callback.answer("🎉 To'g'ri!" if res["is_correct"] else "❌ Noto'g'ri")
    if callback.message.photo:
        try:
            await callback.message.edit_caption(caption=body, parse_mode="HTML", reply_markup=kb)
            return
        except Exception:
            pass
    await edit_or_send(callback, body, kb)


@router.callback_query(F.data == "quiz_top")
async def quiz_leaderboard_callback(callback: CallbackQuery):
    top = get_quiz_leaderboard(10)
    if not top:
        await callback.answer("🏆 Hali o'yinchilar yo'q.", show_alert=True)
        return
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = []
    for i, row in enumerate(top, start=1):
        prefix = medals.get(i, f"{i}.")
        lines.append(
            f"{prefix} ID <code>{row['user_id']}</code> — "
            f"<b>{row['total_correct']}</b> to'g'ri (🔥 {row['best_streak']} streak)"
        )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 O'ynash", callback_data="quiz_play")],
        [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
    ])
    await edit_or_send(callback, "🏆 <b>Top-10 Kinomanlar Reytingi</b>\n\n" + "\n".join(lines), kb)


# ============ QISQA SHARHLAR ============
@router.callback_query(F.data.startswith("rev_list:"))
async def reviews_list_callback(callback: CallbackQuery):
    _, kind, code = callback.data.split(":", 2)
    reviews = get_reviews(kind, code, limit=8)
    item = get_movie(code) if kind == "movie" else get_series(code)
    title = item["title"] if item else f"Kod #{code}"
    if reviews:
        lines = [
            f"• {'⭐' * r['score']} — {escape(r['review'])}"
            for r in reviews
        ]
        body = f"💬 <b>{escape(title)}</b> — foydalanuvchi sharhlari:\n\n" + "\n\n".join(lines)
    else:
        body = f"💬 <b>{escape(title)}</b>\n\nHozircha sharhlar yo'q. Birinchi bo'lib fikr qoldiring!"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Sharh yozish", callback_data=f"rev_add:{kind}:{code}")],
        [InlineKeyboardButton(text="🎬 Kartochkaga qaytish", callback_data=f"pick:{code}")],
    ])
    await callback.answer()
    await callback.message.answer(body, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("rev_add:"))
async def review_add_start(callback: CallbackQuery, state: FSMContext):
    _, kind, code = callback.data.split(":", 2)
    await state.update_data(rev_kind=kind, rev_code=code)
    await state.set_state(AddReview.waiting_text)
    await callback.answer()
    await callback.message.answer(
        "✍️ <b>Qisqa sharhingizni yozing</b> (300 belgigacha, spoylersiz):",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
        ]),
    )


@router.message(Command("cancel"), AddReview.waiting_text)
async def review_add_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("❌ Sharh yozish bekor qilindi.")


@router.message(AddReview.waiting_text)
async def review_add_save(message: Message, state: FSMContext):
    if not message.text or message.text.startswith("/"):
        await message.answer(
            "⚠️ Iltimos, oddiy matn shaklida sharh yozing.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="usr_cancel")],
            ]),
        )
        return
    data = await state.get_data()
    await state.clear()
    already = any(r["user_id"] == message.from_user.id for r in get_reviews(data["rev_kind"], data["rev_code"], limit=100))
    ok = save_review(message.from_user.id, data["rev_kind"], data["rev_code"], message.text)
    if ok:
        if not already:
            add_xp(message.from_user.id, 10)
            await message.answer("✅ Sharhingiz saqlandi! ⚡ +10 XP qo'shildi. Rahmat 💬")
        else:
            await message.answer("✅ Sharhingiz yangilandi! Rahmat 💬")
    else:
        await message.answer("⚠️ Sharh bo'sh bo'lmasligi kerak.")


# ============ ADMIN: VIKTORINA SAVOLI QO'SHISH ============
@router.message(F.text == BTN_QUIZ_ADMIN, F.chat.type == "private", default_state)
@router.message(Command("addquiz"), F.chat.type == "private", default_state)
async def quiz_admin_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    total = count_active_quizzes()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Yangi savol / kadr qo'shish", callback_data="quiz_admin_add")],
        [InlineKeyboardButton(text="🏆 Reytingni ko'rish", callback_data="quiz_top")],
    ])
    await message.answer(
        f"🎮 <b>Viktorina boshqaruvi</b>\n\n"
        f"Faol savollar soni: <b>{total}</b> ta\n"
        f"Har bir to'g'ri javob: <b>+{QUIZ_REWARD_TOKENS} {TOKEN_EMOJI}</b> "
        f"(5 kunlik streak bonusi: +{STREAK_BONUS_TOKENS} {TOKEN_EMOJI}).",
        parse_mode="HTML",
        reply_markup=kb,
    )


@router.callback_query(F.data == "quiz_admin_add")
async def quiz_admin_add_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(AddQuiz.waiting_prompt)
    await callback.answer()
    await callback.message.answer(
        "🖼 <b>1/4 — Kadr (rasm) yoki savol matnini yuboring</b>\n\n"
        "Rasm yuborsangiz, ostiga izoh (caption) ham yozishingiz mumkin.\n"
        "Bekor qilish: /restart",
        parse_mode="HTML",
    )


@router.message(AddQuiz.waiting_prompt)
async def quiz_admin_prompt(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if message.text and message.text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if message.photo:
        photo_id = message.photo[-1].file_id
        q_text = (message.caption or "🖼 Bu kadr qaysi kinodan?").strip()
    elif message.text:
        photo_id = None
        q_text = message.text.strip()
    else:
        await message.answer("⚠️ Rasm yoki matn yuboring (yoki /restart).")
        return
    await state.update_data(q_photo=photo_id, q_text=q_text)
    await state.set_state(AddQuiz.waiting_options)
    await message.answer(
        "📝 <b>2/4 — 4 ta javob variantini yuboring</b> (har birini yangi qatordan yozing):\n\n"
        "<i>Masalan:</i>\nAvatar\nInterstellar\nInception\nMatrix",
        parse_mode="HTML",
    )


@router.message(AddQuiz.waiting_options)
async def quiz_admin_options(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if message.text and message.text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    raw = (message.text or "").strip()
    options = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if len(options) < 2 and "|" in raw:
        options = [p.strip() for p in raw.split("|") if p.strip()]
    if len(options) != 4:
        await message.answer("⚠️ Aynan 4 ta variant yuboring (har biri yangi qatorda).")
        return
    await state.update_data(q_options=options)
    await state.set_state(AddQuiz.waiting_correct)
    rows = [
        [InlineKeyboardButton(text=f"{i + 1}. {opt}"[:55], callback_data=f"qadm_ok:{i}")]
        for i, opt in enumerate(options)
    ]
    await message.answer(
        "✅ <b>3/4 — Qaysi variant to'g'ri?</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("qadm_ok:"), AddQuiz.waiting_correct)
async def quiz_admin_correct(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    idx = int(callback.data.split(":", 1)[1])
    await state.update_data(q_correct=idx)
    await state.set_state(AddQuiz.waiting_code)
    await callback.answer()
    await callback.message.edit_text(
        "🔢 <b>4/4 — Bog'liq kino/serial kodini yuboring</b> (yoki «O'tkazib yuborish» ni bosing):",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭ O'tkazib yuborish", callback_data="qadm_skip_code")]
        ]),
    )


def _save_quiz_from_data(data: dict, movie_code: str | None) -> int:
    return add_quiz_question(
        data["q_text"], data["q_options"], data["q_correct"],
        photo_file_id=data.get("q_photo"), movie_code=movie_code,
    )


@router.callback_query(F.data == "qadm_skip_code", AddQuiz.waiting_code)
async def quiz_admin_skip_code(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    data = await state.get_data()
    await state.clear()
    qid = _save_quiz_from_data(data, None)
    await callback.answer("✅ Saqlandi")
    await callback.message.edit_text(f"✅ Viktorina savoli #{qid} qo'shildi!")


@router.message(AddQuiz.waiting_code)
async def quiz_admin_code(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if message.text and message.text.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    code = (message.text or "").strip()
    if not (get_movie(code) or get_series(code)):
        await message.answer("⚠️ Bunday kodli kino/serial topilmadi. Boshqa kod yozing yoki «O'tkazib yuborish» ni bosing.")
        return
    data = await state.get_data()
    await state.clear()
    qid = _save_quiz_from_data(data, code)
    await message.answer(f"✅ Viktorina savoli #{qid} qo'shildi (kod: <code>{escape(code)}</code>)!", parse_mode="HTML")
