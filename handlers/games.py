"""3-bosqich: O'yinlar Markazi — Emoji topishmoq, Sirli Quti, 1v1 Duel va Guruh o'yini."""

from html import escape
from urllib.parse import quote
from aiogram import Router, F
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import (
    ADMIN_IDS,
    TOKEN_EMOJI,
    TOKEN_NAME,
    FREE_DAILY_QUIZ_LIMIT,
    QUIZ_DAILY_TOKEN_LIMIT,
    FREE_DAILY_BOX_LIMIT,
    PREMIUM_BOX_LIMITS,
    PREMIUM_TOKEN_MULTIPLIER,
    DAILY_GAME_TOKEN_CAP,
    GROUP_DAILY_TOKEN_LIMIT,
    GROUP_GAME_COOLDOWN_SECONDS,
    DUEL_DAILY_TOKEN_LIMIT,
    DUEL_QUESTIONS_COUNT,
    DUEL_WIN_TOKENS,
    DUEL_DRAW_TOKENS,
    XP_PER_CORRECT,
    XP_PER_DUEL_WIN,
    XP_PER_BOX,
)
from db import (
    get_premium_tier,
    get_tokens,
    get_user_game_profile,
    get_daily_usage,
    get_group_cooldown_left,
    consume_daily_limit,
    get_next_emoji_puzzle,
    submit_emoji_answer,
    open_lucky_box,
    create_duel,
    get_duel,
    join_duel,
    get_duel_question,
    submit_duel_answer,
    start_group_question,
    answer_group_question,
    get_group_leaderboard,
    get_global_xp_leaderboard,
    create_battle,
    list_active_battles,
    get_next_battle_for_user,
    vote_battle,
    delete_battle,
)
from services.hooks import hooks
from services.ui import edit_or_send

router = Router(name="games")


def _box_limit_for_tier(tier: int) -> int:
    return PREMIUM_BOX_LIMITS.get(tier, FREE_DAILY_BOX_LIMIT)


async def _gate_ok(chat_id: int, user_id: int) -> bool:
    if hooks.pass_gate:
        return await hooks.pass_gate(chat_id, user_id)
    return True


def _limit_reached_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💎 Cheksiz o'ynash (Premium)", callback_data="buy_premium")],
        [InlineKeyboardButton(text="🎁 Sirli Qutini ochish", callback_data="lucky_box_menu")],
        [InlineKeyboardButton(text="⚔️ 1v1 Do'st bilan Duel", callback_data="duel_menu")],
        [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
    ])


def _limit_reached_text(used: int) -> str:
    return (
        f"⚡ <b>Bugungi bepul o'yin energiyasi tugadi ({used}/{FREE_DAILY_QUIZ_LIMIT}).</b>\n\n"
        "💎 <b>Premium</b> obunachilar esa:\n"
        "• ♾ <b>Cheksiz</b> viktorina va emoji o'ynaydi (XP uchun)\n"
        f"• {TOKEN_EMOJI} Kunlik o'yin token limiti: <b>{DAILY_GAME_TOKEN_CAP} {TOKEN_EMOJI}</b>\n"
        "• 🎁 Kuniga <b>2 ta Sirli Quti</b> ochadi\n\n"
        "Hoziroq Premium oling yoki 1v1 Duel / Sirli Qutida omadingizni sinang 👇"
    )


def _hub_text_and_kb(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    tier = get_premium_tier(user_id)
    gp = get_user_game_profile(user_id)
    balance = get_tokens(user_id)
    box_limit = _box_limit_for_tier(tier)
    box_left = max(0, box_limit - gp["box_used_today"])
    tok_used = gp.get("game_tokens_today", 0)
    tok_left = max(0, DAILY_GAME_TOKEN_CAP - tok_used)
    qtok_used = gp.get("quiz_tokens_today", 0)
    qtok_left = max(0, QUIZ_DAILY_TOKEN_LIMIT - qtok_used)
    xp_next = f"/{gp['next_xp']}" if gp["next_xp"] else " (MAX)"

    if tier > 0:
        energy_line = "♾ Cheksiz energiya (💎 Premium • XP uchun)"
    else:
        quiz_left = max(0, FREE_DAILY_QUIZ_LIMIT - gp["quiz_used_today"])
        energy_line = f"⚡ Bugungi energiya: <b>{quiz_left}/{FREE_DAILY_QUIZ_LIMIT}</b> (Premium'da cheksiz)"

    text = (
        "🎮✨ <b>UZFILM O'yinlar Markazi</b>\n\n"
        f"Unvon: {gp['emoji']} <b>{gp['title']}</b> ({gp['xp']}{xp_next} XP)\n"
        f"{TOKEN_EMOJI} Balans: <b>{balance} {TOKEN_NAME}</b> • 🏆 G'alabalar: <b>{gp['wins']}</b>\n"
        f"{energy_line}\n"
        f"🪙 Bugungi o'yin tokenlari: <b>{tok_left}/{DAILY_GAME_TOKEN_CAP}</b> (savollardan: <b>{qtok_left}/{QUIZ_DAILY_TOKEN_LIMIT}</b>)\n"
        f"🎁 Bugungi Sirli Qutilar: <b>{box_left}/{box_limit}</b>\n\n"
        "O'yinni tanlang va token + XP yig'ing 👇"
    )

    group_btn = (
        InlineKeyboardButton(
            text="👥 Guruhda o'ynash",
            url=f"https://t.me/{hooks.bot_username}?startgroup=kinogame",
        )
        if hooks.bot_username
        else InlineKeyboardButton(text="👥 Guruhda o'ynash", callback_data="group_game_info")
    )

    rows = [
        [
            InlineKeyboardButton(text="🖼 Kadrdan Top", callback_data="quiz_play"),
            InlineKeyboardButton(text="🎭 Emojidan Top", callback_data="emoji_play"),
        ],
        [
            InlineKeyboardButton(text="⚔️ 1v1 Duel", callback_data="duel_menu"),
            InlineKeyboardButton(text="🔥 Kino Battle", callback_data="battle_play"),
        ],
        [
            InlineKeyboardButton(text=f"🎁 Sirli Quti ({box_left})", callback_data="lucky_box_menu"),
            InlineKeyboardButton(text="🪪 Pasportim", callback_data="passport_send"),
        ],
        [
            group_btn,
            InlineKeyboardButton(text="🏆 Top Kinomanlar", callback_data="games_top"),
        ],
    ]
    if tier == 0:
        rows.append([InlineKeyboardButton(text="💎 Cheksiz O'yin & 2 ta Quti (Premium)", callback_data="buy_premium")])
    rows.append([InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("games"), F.chat.type == "private")
async def games_command(message: Message):
    if not await _gate_ok(message.chat.id, message.from_user.id):
        return
    text, kb = _hub_text_and_kb(message.from_user.id)
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "game_hub")
async def game_hub_callback(callback: CallbackQuery):
    if not await _gate_ok(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    text, kb = _hub_text_and_kb(callback.from_user.id)
    await edit_or_send(callback, text, kb)


# ============ EMOJI TOPISHMOQ ============
async def _send_emoji_screen(target, user_id: int):
    tier = get_premium_tier(user_id)
    if tier == 0:
        used = get_daily_usage(user_id, "quiz")
        if used >= FREE_DAILY_QUIZ_LIMIT:
            await edit_or_send(target, _limit_reached_text(used), _limit_reached_markup())
            return

    puzzle = get_next_emoji_puzzle(user_id)
    if not puzzle:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🖼 Kadrdan Top", callback_data="quiz_play")],
            [InlineKeyboardButton(text="⚔️ 1v1 Duel", callback_data="duel_menu")],
            [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
        ])
        await edit_or_send(
            target,
            "🎭 <b>Emojidan Kinoni Top</b>\n\n"
            "👏 Zo'r! Hozircha barcha emoji topishmoqlarini yechdingiz.\n"
            "Boshqa o'yinlarda davom eting 👇",
            kb,
        )
        return

    reward = PREMIUM_TOKEN_MULTIPLIER if tier > 0 else 1
    body = (
        "🎭 <b>Emojidan Kinoni Top!</b>\n"
        f"Mukofot: <b>+{reward} {TOKEN_EMOJI}</b> • <b>+{XP_PER_CORRECT} XP</b>\n\n"
        f"👉  {puzzle['emojis']}  👈\n\n"
        "Bu emojilar qaysi filmni anglatadi?"
    )
    rows = [
        [InlineKeyboardButton(text=f"{idx + 1}. {opt}"[:60], callback_data=f"emoji_ans:{puzzle['id']}:{idx}")]
        for idx, opt in enumerate(puzzle["options"])
    ]
    rows.append([
        InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"),
    ])
    await edit_or_send(target, body, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data == "emoji_play")
async def emoji_play_callback(callback: CallbackQuery):
    if not await _gate_ok(callback.message.chat.id, callback.from_user.id):
        await callback.answer()
        return
    await _send_emoji_screen(callback, callback.from_user.id)


@router.callback_query(F.data.startswith("emoji_ans:"))
async def emoji_answer_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    _, pid_str, idx_str = callback.data.split(":", 2)
    tier = get_premium_tier(uid)
    if tier == 0:
        allowed, used = consume_daily_limit(uid, "quiz", FREE_DAILY_QUIZ_LIMIT)
        if not allowed:
            await edit_or_send(callback, _limit_reached_text(used), _limit_reached_markup())
            return

    reward = PREMIUM_TOKEN_MULTIPLIER if tier > 0 else 1
    res = submit_emoji_answer(
        uid, int(pid_str), int(idx_str),
        reward_tokens=reward, xp_reward=XP_PER_CORRECT,
        daily_source_limit=QUIZ_DAILY_TOKEN_LIMIT,
        daily_token_cap=DAILY_GAME_TOKEN_CAP,
    )
    if res is None:
        await callback.answer("ℹ️ Siz bu topishmoqqa allaqachon javob bergansiz.", show_alert=True)
        return

    if res["is_correct"]:
        if res["tokens_earned"] > 0:
            verdict = (
                f"✅ <b>To'g'ri topdingiz!</b>\n"
                f"{TOKEN_EMOJI} <b>+{res['tokens_earned']} {TOKEN_NAME}</b> va ⚡ <b>+{res['xp_earned']} XP</b> qo'shildi!"
            )
        else:
            verdict = (
                f"✅ <b>To'g'ri topdingiz!</b>\n"
                f"⚡ <b>+{res['xp_earned']} XP</b> qo'shildi! "
                f"(Kunlik savol token limiti tugagan: {QUIZ_DAILY_TOKEN_LIMIT}/{QUIZ_DAILY_TOKEN_LIMIT} {TOKEN_EMOJI})"
            )
    else:
        verdict = (
            f"❌ <b>Xato.</b> To'g'ri javob: <b>{escape(res['correct_answer'])}</b>\n"
            f"⚡ Ishtirok uchun: +{res['xp_earned']} XP"
        )

    rows = []
    if res.get("movie_code"):
        rows.append([InlineKeyboardButton(text="🎬 Shu kinoni ko'rish", callback_data=f"pick:{res['movie_code']}")])
    rows.append([
        InlineKeyboardButton(text="➡️ Keyingi topishmoq", callback_data="emoji_play"),
        InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub"),
    ])
    await callback.answer("🎉 To'g'ri!" if res["is_correct"] else "❌ Noto'g'ri")
    await edit_or_send(callback, verdict, InlineKeyboardMarkup(inline_keyboard=rows))


# ============ SIRLI KINO QUTISI ============
@router.callback_query(F.data == "lucky_box_menu")
async def lucky_box_menu_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    tier = get_premium_tier(uid)
    limit = _box_limit_for_tier(tier)
    used = get_daily_usage(uid, "box")
    left = max(0, limit - used)

    text = (
        "🎁 <b>Sirli Kino Qutisi</b>\n\n"
        f"Bugungi qolgan imkoniyat: <b>{left}/{limit}</b>\n\n"
        "<b>Qutidan nimalar chiqishi mumkin?</b>\n"
        f"• {TOKEN_EMOJI} +1 dan +5 gacha {TOKEN_NAME}\n"
        "• ⚡ +25–35 XP (Unvonni tez oshirish uchun)\n"
        "• 💎 <b>1 kunlik bepul Standart Premium</b> (omadli foydalanuvchilarga!)\n\n"
        "3 ta qutidan birini tanlang 👇"
    )
    rows = []
    if left > 0:
        rows.append([
            InlineKeyboardButton(text="🎁 1-Quti", callback_data="lucky_box_open:1"),
            InlineKeyboardButton(text="🎁 2-Quti", callback_data="lucky_box_open:2"),
            InlineKeyboardButton(text="🎁 3-Quti", callback_data="lucky_box_open:3"),
        ])
    else:
        rows.append([InlineKeyboardButton(text="💎 Premium olish (kuniga 2 ta quti!)", callback_data="buy_premium")])
    rows.append([
        InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub"),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu"),
    ])
    await edit_or_send(callback, text, InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("lucky_box_open:"))
async def lucky_box_open_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    box_num = callback.data.split(":", 1)[1]
    tier = get_premium_tier(uid)
    limit = _box_limit_for_tier(tier)
    res = open_lucky_box(uid, tier, limit, xp_reward=XP_PER_BOX, daily_token_cap=DAILY_GAME_TOKEN_CAP)
    if res is None:
        await callback.answer("⏳ Bugungi qutilar tugadi! Ertaga keling yoki Premium oling.", show_alert=True)
        return

    left = max(0, res["limit"] - res["used"])
    rank = res["rank"]
    body = (
        f"🎉 <b>{box_num}-Quti ochildi!</b>\n\n"
        f"🏆 Yutug'ingiz: <b>{res['label']}</b>\n"
        f"⚡ Jami XP: <b>{rank['xp']}</b> ({rank['emoji']} {rank['title']})\n"
        f"🎁 Bugun qolgan qutilar: <b>{left}/{res['limit']}</b>"
    )
    rows = []
    if left > 0:
        rows.append([InlineKeyboardButton(text="🎁 Yana quti ochish", callback_data="lucky_box_menu")])
    elif tier == 0:
        rows.append([InlineKeyboardButton(text="💎 Premium bilan kuniga 2 ta oching!", callback_data="buy_premium")])
    rows.append([InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")])
    await callback.answer("🎁 Tabriklaymiz!")
    await edit_or_send(callback, body, InlineKeyboardMarkup(inline_keyboard=rows))


# ============ 1v1 KINO DUEL ============
@router.callback_query(F.data == "duel_menu")
async def duel_menu_callback(callback: CallbackQuery):
    text = (
        "⚔️ <b>1v1 Kino Duel</b>\n\n"
        f"Do'stingizni bellashuvga chaqiring! Ikkalangizga ham bir xil <b>{DUEL_QUESTIONS_COUNT} ta</b> savol beriladi.\n"
        f"🏆 G'olibga: <b>+{DUEL_WIN_TOKENS} {TOKEN_EMOJI}</b> va <b>+{XP_PER_DUEL_WIN} XP</b> (kunlik duel limiti: {DUEL_DAILY_TOKEN_LIMIT} {TOKEN_EMOJI})!\n"
        "🤝 Durangda: XP beriladi (token berilmaydi).\n\n"
        "Yangi duel yarating va havolani do'stingizga yuboring 👇"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚔️ Yangi Duel yaratish", callback_data="duel_create")],
        [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
    ])
    await edit_or_send(callback, text, kb)


def _duel_share_url(code: str) -> str | None:
    if not hooks.bot_username:
        return None
    link = f"https://t.me/{hooks.bot_username}?start=duel_{code}"
    return f"https://t.me/share/url?url={quote(link)}&text={quote('⚔️ Men bilan 1v1 Kino Duel o‘ynaysanmi? Kim zo‘r kinoman ekanini sinaymiz!')}"


@router.callback_query(F.data == "duel_create")
async def duel_create_callback(callback: CallbackQuery):
    uid = callback.from_user.id
    duel = create_duel(uid, count=DUEL_QUESTIONS_COUNT)
    if not duel:
        await callback.answer("❌ Savollar topilmadi.", show_alert=True)
        return
    code = duel["code"]
    share_url = _duel_share_url(code)
    link_txt = f"<code>https://t.me/{hooks.bot_username}?start=duel_{code}</code>" if hooks.bot_username else f"<code>duel_{code}</code>"
    rows = []
    if share_url:
        rows.append([InlineKeyboardButton(text="📤 Do'stga yuborish", url=share_url)])
    rows.append([InlineKeyboardButton(text="▶️ Savollarni boshlash", callback_data=f"duel_play:{code}")])
    rows.append([InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")])
    await edit_or_send(
        callback,
        f"⚔️ <b>Duel tayyor!</b> (Kod: <code>{code}</code>)\n\n"
        f"1️⃣ «📤 Do'stga yuborish» tugmasi orqali do'stingizga havolani yuboring:\n{link_txt}\n\n"
        "2️⃣ O'zingiz hoziroq «▶️ Savollarni boshlash»ni bosib javob berishingiz mumkin!",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


async def open_duel_for_user(target, user_id: int, code: str):
    duel = get_duel(code)
    if not duel:
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")]])
        await edit_or_send(target, "❌ Bunday duel topilmadi yoki eskirgan.", kb)
        return

    if user_id != duel["creator_id"] and duel["opponent_id"] is None and duel["status"] == "open":
        duel = join_duel(code, user_id)

    if user_id not in (duel["creator_id"], duel["opponent_id"]):
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⚔️ Yangi Duel yaratish", callback_data="duel_create")]])
        await edit_or_send(target, "⚠️ Bu duelda allaqachon 2 ta o'yinchi bor. O'zingiz yangi duel yarating!", kb)
        return

    if duel["status"] == "finished":
        await _show_duel_finished(target, duel, user_id)
        return

    q = get_duel_question(duel, user_id)
    if not q:
        share_url = _duel_share_url(code)
        rows = [[InlineKeyboardButton(text="📤 Do'stga yuborish", url=share_url)]] if share_url and not duel["opponent_id"] else []
        rows.append([InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")])
        await edit_or_send(
            target,
            f"⏳ <b>Duel #{code}</b>\n\n"
            "Siz barcha savollarga javob berib bo'ldingiz! Raqibingiz tugatishi bilan natija sizga yuboriladi.",
            InlineKeyboardMarkup(inline_keyboard=rows),
        )
        return

    body = (
        f"⚔️ <b>1v1 Duel #{code}</b> • Savol <b>{q['index'] + 1}/{q['total']}</b>\n\n"
        f"{q['question_text']}"
    )
    rows = [
        [InlineKeyboardButton(text=f"{idx + 1}. {opt}"[:60], callback_data=f"duel_ans:{code}:{idx}")]
        for idx, opt in enumerate(q["options"])
    ]
    await edit_or_send(target, body, InlineKeyboardMarkup(inline_keyboard=rows))


def _duel_result_text(duel_res: dict, viewer_id: int) -> str:
    c_score = duel_res["creator_score"]
    o_score = duel_res["opponent_score"]
    winner = duel_res["winner_id"]
    my_tokens = duel_res.get("creator_tokens") if viewer_id == duel_res["creator_id"] else duel_res.get("opponent_tokens")
    if winner == 0:
        verdict = "🤝 <b>Durang!</b> Har ikkalangizga <b>+15 XP</b> berildi."
    elif winner == viewer_id:
        if my_tokens is not None and my_tokens == 0:
            verdict = f"🏆 <b>G'ALABA!</b> <b>+{XP_PER_DUEL_WIN} XP</b> berildi (kunlik token limiti to'lgan)."
        else:
            earned = my_tokens if my_tokens is not None else DUEL_WIN_TOKENS
            verdict = f"🏆 <b>G'ALABA!</b> Sizga <b>+{earned} {TOKEN_EMOJI}</b> va <b>+{XP_PER_DUEL_WIN} XP</b> berildi!"
    else:
        verdict = "😔 <b>Bu safar raqib g'olib chiqdi.</b> Keyingi duelda albatta yutasiz! (+15 XP)"

    my_score = c_score if viewer_id == duel_res["creator_id"] else o_score
    opp_score = o_score if viewer_id == duel_res["creator_id"] else c_score
    return (
        f"⚔️ <b>Duel #{duel_res['code']} yakunlandi!</b>\n\n"
        f"📊 Hisob: Siz <b>{my_score}</b> : <b>{opp_score}</b> Raqib\n\n"
        f"{verdict}"
    )


async def _show_duel_finished(target, duel: dict, viewer_id: int):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚔️ Yana Duel o'ynash", callback_data="duel_create")],
        [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
    ])
    await edit_or_send(target, _duel_result_text(duel, viewer_id), kb)


@router.callback_query(F.data.startswith("duel_play:"))
async def duel_play_callback(callback: CallbackQuery):
    code = callback.data.split(":", 1)[1]
    await open_duel_for_user(callback, callback.from_user.id, code)


@router.callback_query(F.data.startswith("duel_ans:"))
async def duel_answer_callback(callback: CallbackQuery):
    _, code, idx_str = callback.data.split(":", 2)
    uid = callback.from_user.id
    res = submit_duel_answer(
        code, uid, int(idx_str),
        win_tokens=DUEL_WIN_TOKENS, xp_win=XP_PER_DUEL_WIN,
        draw_tokens=DUEL_DRAW_TOKENS,
        daily_source_limit=DUEL_DAILY_TOKEN_LIMIT,
        daily_token_cap=DAILY_GAME_TOKEN_CAP,
    )
    if res is None:
        await callback.answer("ℹ️ Bu savol allaqachon o'tib ketgan.", show_alert=True)
        return

    await callback.answer("✅ To'g'ri!" if res["is_correct"] else f"❌ Xato! ({res['correct_answer']})")

    if res["just_finished"]:
        other_id = res["opponent_id"] if uid == res["creator_id"] else res["creator_id"]
        if other_id:
            try:
                await callback.bot.send_message(
                    other_id,
                    _duel_result_text(res, other_id),
                    parse_mode="HTML",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="⚔️ Qayta Duel", callback_data="duel_create")],
                        [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
                    ]),
                )
            except Exception:
                pass
        await _show_duel_finished(callback, res, uid)
        return

    await open_duel_for_user(callback, uid, code)


# ============ GURUH O'YINI ============
@router.callback_query(F.data == "group_game_info")
async def group_game_info_callback(callback: CallbackQuery):
    await callback.answer(
        "Botni istalgan Telegram guruhiga qo'shib /kinogame buyrug'ini yuboring!",
        show_alert=True,
    )


def _group_question_kb(qid: int, options: list[str]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{idx + 1}. {opt}"[:60], callback_data=f"grp_ans:{qid}:{idx}")]
        for idx, opt in enumerate(options)
    ]
    bottom = [InlineKeyboardButton(text="🏆 Guruh reytingi", callback_data="grp_top")]
    if hooks.bot_username:
        bottom.append(InlineKeyboardButton(text="🎬 Botga kirish", url=f"https://t.me/{hooks.bot_username}"))
    rows.append(bottom)
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("kinogame"), F.chat.type.in_({"group", "supergroup"}))
async def group_kinogame_command(message: Message):
    wait = get_group_cooldown_left(message.chat.id, GROUP_GAME_COOLDOWN_SECONDS)
    if wait > 0:
        await message.answer(f"⏳ Biroz kuting! Yangi savolni {wait} soniyadan keyin boshlash mumkin.")
        return
    q = start_group_question(message.chat.id)
    if not q:
        await message.answer("⚠️ Hozircha savollar topilmadi.")
        return
    text = (
        "🎮 <b>Guruh Kino-Viktorinasi!</b>\n"
        f"Kim birinchi to'g'ri topsa — <b>+1 ball</b>, <b>+{XP_PER_CORRECT} XP</b> va "
        f"<b>+1 {TOKEN_EMOJI}</b> (kunlik limit: {GROUP_DAILY_TOKEN_LIMIT} {TOKEN_EMOJI})!\n\n"
        f"{q['question_text']}"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=_group_question_kb(q["id"], q["options"]))


@router.callback_query(F.data == "grp_next")
async def group_next_callback(callback: CallbackQuery):
    if callback.message.chat.type not in ("group", "supergroup"):
        await callback.answer()
        return
    wait = get_group_cooldown_left(callback.message.chat.id, GROUP_GAME_COOLDOWN_SECONDS)
    if wait > 0:
        await callback.answer(f"⏳ {wait} soniyadan keyin yangi savol ochishingiz mumkin.", show_alert=True)
        return
    q = start_group_question(callback.message.chat.id)
    if not q:
        await callback.answer("Savollar topilmadi.", show_alert=True)
        return
    text = (
        "🎮 <b>Guruh Kino-Viktorinasi!</b>\n"
        f"Kim birinchi to'g'ri topsa — <b>+1 ball</b>, <b>+{XP_PER_CORRECT} XP</b> va "
        f"<b>+1 {TOKEN_EMOJI}</b> (kunlik limit: {GROUP_DAILY_TOKEN_LIMIT} {TOKEN_EMOJI})!\n\n"
        f"{q['question_text']}"
    )
    await callback.answer()
    await callback.message.answer(text, parse_mode="HTML", reply_markup=_group_question_kb(q["id"], q["options"]))


@router.callback_query(F.data.startswith("grp_ans:"))
async def group_answer_callback(callback: CallbackQuery):
    if callback.message.chat.type not in ("group", "supergroup"):
        await callback.answer()
        return
    _, _qid_str, idx_str = callback.data.split(":", 2)
    res = answer_group_question(
        callback.message.chat.id,
        callback.from_user.id,
        callback.from_user.full_name,
        int(idx_str),
        reward_tokens=1,
        xp_reward=XP_PER_CORRECT,
        daily_source_limit=GROUP_DAILY_TOKEN_LIMIT,
        daily_token_cap=DAILY_GAME_TOKEN_CAP,
    )
    if res["status"] == "closed":
        await callback.answer("⏳ Bu savolga allaqachon to'g'ri javob berilgan!", show_alert=False)
        return
    if res["status"] == "wrong":
        await callback.answer("❌ Xato! Boshqa variantni sinang.", show_alert=False)
        return

    await callback.answer("🏆 Siz birinchi topdingiz!")
    bottom = [
        InlineKeyboardButton(text="➡️ Keyingi savol", callback_data="grp_next"),
        InlineKeyboardButton(text="🏆 Reyting", callback_data="grp_top"),
    ]
    rows = [bottom]
    if hooks.bot_username:
        rows.append([InlineKeyboardButton(text="🎬 Botda kino va VIP o'yinlar", url=f"https://t.me/{hooks.bot_username}")])
    if res["tokens_earned"] > 0:
        reward_txt = f"<b>+{res['tokens_earned']} {TOKEN_EMOJI}</b> va <b>+{res['xp_earned']} XP</b>"
    else:
        reward_txt = f"<b>+{res['xp_earned']} XP</b> (kunlik token limiti to'lgan)"
    try:
        await callback.message.edit_text(
            f"🏆 <b>{escape(res['winner_name'])}</b> birinchi bo'lib to'g'ri topdi!\n\n"
            f"✅ Javob: <b>{escape(res['correct_answer'])}</b>\n"
            f"Mukofot: {reward_txt}",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
    except Exception:
        pass


@router.callback_query(F.data == "grp_top")
async def group_top_callback(callback: CallbackQuery):
    top = get_group_leaderboard(callback.message.chat.id, limit=10)
    if not top:
        await callback.answer("🏆 Guruhda hali ochko to'plaganlar yo'q.", show_alert=True)
        return
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = [
        f"{medals.get(i, f'{i}.')} <b>{escape(r['full_name'])}</b> — {r['score']} ball"
        for i, r in enumerate(top, start=1)
    ]
    await callback.answer()
    await callback.message.answer(
        "🏆 <b>Guruh Kinomanlari Reytingi</b>\n\n" + "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ O'yinni davom ettirish", callback_data="grp_next")]
        ]),
    )


# ============ UMUMIY XP REYTINGI ============
@router.callback_query(F.data == "games_top")
async def games_top_callback(callback: CallbackQuery):
    top = get_global_xp_leaderboard(10)
    if not top:
        await callback.answer("🏆 Hali o'yinchilar reytingi shakllanmagan.", show_alert=True)
        return
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    lines = []
    for i, row in enumerate(top, start=1):
        prefix = medals.get(i, f"{i}.")
        prem = " 💎" if get_premium_tier(row["user_id"]) > 0 else ""
        lines.append(
            f"{prefix} {row['rank_emoji']} ID <code>{row['user_id']}</code>{prem} — "
            f"<b>{row['xp']} XP</b> ({row['wins']} g'alaba)"
        )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
        [InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="home_menu")],
    ])
    await edit_or_send(callback, "🏆 <b>O'zbekiston Top Kinomanlari (XP)</b>\n\n" + "\n".join(lines), kb)


# ============ KINO BATTLE ============
class AddBattle(StatesGroup):
    waiting_spec = State()


def _battle_results_text(b: dict, extra: str = "") -> str:
    va, vb = b["votes_a"], b["votes_b"]
    total = max(1, va + vb)
    pa = round(va * 100 / total)
    pb = 100 - pa if (va + vb) > 0 else 0
    if va + vb == 0:
        pa, pb = 50, 50
    return (
        "🔥 <b>Kino Battle — Qaysi biri zo'r?</b>\n\n"
        f"1️⃣ <b>{escape(b['title_a'])}</b> — <b>{va}</b> ovoz ({pa}%)\n"
        f"2️⃣ <b>{escape(b['title_b'])}</b> — <b>{vb}</b> ovoz ({pb}%)\n"
        f"{extra}"
    )


@router.callback_query(F.data == "battle_play")
async def battle_play_callback(callback: CallbackQuery):
    b = get_next_battle_for_user(callback.from_user.id)
    if not b:
        await callback.answer("🔥 Hozircha faol Kino Battle yo'q.", show_alert=True)
        return

    if b.get("already_voted"):
        rows = []
        watch_row = []
        if b.get("code_a"):
            watch_row.append(InlineKeyboardButton(text=f"🎬 {b['title_a'][:20]}", callback_data=f"pick:{b['code_a']}"))
        if b.get("code_b"):
            watch_row.append(InlineKeyboardButton(text=f"🎬 {b['title_b'][:20]}", callback_data=f"pick:{b['code_b']}"))
        if watch_row:
            rows.append(watch_row)
        rows.append([InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")])
        await edit_or_send(
            callback,
            _battle_results_text(b, "\n✅ Siz barcha faol battllarda ovoz bergansiz!"),
            InlineKeyboardMarkup(inline_keyboard=rows),
        )
        return

    rows = [
        [InlineKeyboardButton(text=f"1️⃣ {b['title_a']}"[:60], callback_data=f"battle_vote:{b['id']}:a")],
        [InlineKeyboardButton(text=f"2️⃣ {b['title_b']}"[:60], callback_data=f"battle_vote:{b['id']}:b")],
        [InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub")],
    ]
    await edit_or_send(
        callback,
        _battle_results_text(b, "\n⚡ Ovoz bering va <b>+5 XP</b> oling!"),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("battle_vote:"))
async def battle_vote_callback(callback: CallbackQuery):
    _, bid_str, choice = callback.data.split(":", 2)
    res = vote_battle(callback.from_user.id, int(bid_str), choice, xp_reward=5)
    if res is None:
        await callback.answer("ℹ️ Siz bu battle'da allaqachon ovoz bergansiz.", show_alert=True)
        return
    await callback.answer("🔥 Ovozingiz qabul qilindi! +5 XP")
    rows = []
    watch_row = []
    if res.get("code_a"):
        watch_row.append(InlineKeyboardButton(text=f"🎬 {res['title_a'][:20]}", callback_data=f"pick:{res['code_a']}"))
    if res.get("code_b"):
        watch_row.append(InlineKeyboardButton(text=f"🎬 {res['title_b'][:20]}", callback_data=f"pick:{res['code_b']}"))
    if watch_row:
        rows.append(watch_row)
    rows.append([
        InlineKeyboardButton(text="➡️ Keyingi Battle", callback_data="battle_play"),
        InlineKeyboardButton(text="🎮 O'yinlar markazi", callback_data="game_hub"),
    ])
    await edit_or_send(
        callback,
        _battle_results_text(res, f"\n✅ Ovozingiz qo'shildi! ⚡ <b>+{res['xp_earned']} XP</b>"),
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


def _admin_battles_view() -> tuple[str, InlineKeyboardMarkup]:
    battles = list_active_battles(10)
    rows = [[InlineKeyboardButton(text="➕ Yangi Battle qo'shish", callback_data="battle_admin_add")]]
    if not battles:
        return "🔥 <b>Kino Battle boshqaruvi</b>\n\nHozircha faol battle yo'q.", InlineKeyboardMarkup(inline_keyboard=rows)
    lines = []
    for b in battles:
        lines.append(f"• #{b['id']} {escape(b['title_a'])} ({b['votes_a']}) vs {escape(b['title_b'])} ({b['votes_b']})")
        rows.append([InlineKeyboardButton(text=f"🗑 O'chirish #{b['id']}", callback_data=f"battle_admin_del:{b['id']}")])
    return "🔥 <b>Kino Battle boshqaruvi</b>\n\n" + "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("addbattle"), F.chat.type == "private", default_state)
async def admin_battle_command(message: Message, command: CommandObject):
    if message.from_user.id not in ADMIN_IDS:
        return
    raw = (command.args or "").strip()
    if "|" in raw:
        left, right = [p.strip() for p in raw.split("|", 1)]
        if left and right:
            bid = create_battle(left, right)
            await message.answer(f"✅ Battle #{bid} yaratildi: <b>{escape(left)}</b> vs <b>{escape(right)}</b>", parse_mode="HTML")
            return
    text, kb = _admin_battles_view()
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data == "battle_admin_add")
async def admin_battle_add_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    await state.set_state(AddBattle.waiting_spec)
    await callback.answer()
    await callback.message.answer(
        "🔥 <b>Yangi Kino Battle</b>\n\n"
        "Ikki film nomini <code>|</code> belgisi bilan ajratib yuboring:\n"
        "<code>Avatar | Interstellar</code>\n\nBekor qilish: /restart",
        parse_mode="HTML",
    )


@router.message(AddBattle.waiting_spec)
async def admin_battle_add_save(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    txt = (message.text or "").strip()
    if txt.startswith("/restart"):
        await state.clear()
        await message.answer("🔄 Bekor qilindi.")
        return
    if "|" not in txt:
        await message.answer("⚠️ Ikki filmni <code>|</code> bilan ajrating. Masalan: <code>Avatar | Titanik</code>", parse_mode="HTML")
        return
    left, right = [p.strip() for p in txt.split("|", 1)]
    if not left or not right:
        await message.answer("⚠️ Ikkala film nomi ham bo'sh bo'lmasligi kerak.")
        return
    await state.clear()
    create_battle(left, right)
    text, kb = _admin_battles_view()
    await message.answer(f"✅ Battle yaratildi!\n\n{text}", parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("battle_admin_del:"))
async def admin_battle_delete(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    bid = int(callback.data.split(":", 1)[1])
    delete_battle(bid)
    await callback.answer("🗑 O'chirildi")
    text, kb = _admin_battles_view()
    await edit_or_send(callback, text, kb)
