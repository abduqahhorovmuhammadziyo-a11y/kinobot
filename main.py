import asyncio
import os
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery,
    ReplyKeyboardMarkup, KeyboardButton, ChatMemberUpdated
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup, default_state
from aiogram.fsm.storage.memory import MemoryStorage

from db import (
    init_db,
    add_movie, get_movie, delete_movie, count_movies,
    add_series, get_series, delete_series, count_series,
    add_episode, get_episodes, get_episodes_count, get_next_episode_number, delete_episode,
    add_user, get_all_users, count_users, remove_user
)

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# ============ SOZLAMALAR ============
CHANNEL_1 = "@httpts_uzfilm"
CHANNEL_2 = "@rekuzfilm"
CHANNEL_3_ID = -1002468619424  # private kanal - faqat ID orqali tekshiriladi
CHANNEL_3_INVITE_LINK = "https://t.me/+Y1nz2K6LcsU1NWFi"
ANNOUNCE_CHANNEL = "@httpts_uzfilm"

MOVIE_STORAGE_CHANNEL_ID = -1004476807027
SERIES_STORAGE_CHANNEL_ID = -1004449497780

ADMIN_IDS = [8468558516]

BOT_USERNAME = None

# Tugma matnlari - bitta manbadan, klaviatura va filtr bir xil bo'lishi uchun
BTN_ADD_MOVIE = "➕ Kino qo'shish"
BTN_DEL_MOVIE = "🗑 Kino o'chirish"
BTN_ADD_SERIES = "📺 Serial qo'shish"
BTN_DEL_SERIES = "🗑 Serial o'chirish"
BTN_ADD_EPISODE = "🎬 Qism qo'shish"
BTN_DEL_EPISODE = "✂️ Qism o'chirish"
BTN_STATS = "📊 Statistika"
BTN_BROADCAST = "📢 Reklama yuborish"
BTN_ORDER = "🎬 Kino buyurtma berish"
BTN_ALL_MOVIES = "📂 Barcha kinolar"
# =====================================


class AddMovie(StatesGroup):
    waiting_code = State()
    waiting_video = State()
    waiting_poster = State()
    waiting_info = State()


class DeleteMovie(StatesGroup):
    waiting_code = State()


class AddSeries(StatesGroup):
    waiting_code = State()
    waiting_seasons_count = State()
    waiting_episodes_count = State()
    waiting_episode_video = State()
    waiting_poster = State()
    waiting_info = State()


class DeleteSeries(StatesGroup):
    waiting_code = State()


class AddEpisode(StatesGroup):
    waiting_code = State()
    waiting_season = State()
    waiting_video = State()


class DeleteEpisode(StatesGroup):
    waiting_code = State()
    waiting_season = State()
    waiting_episode = State()


class AnnouncePromo(StatesGroup):
    waiting_video = State()


class Broadcast(StatesGroup):
    waiting_content = State()


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def code_exists(code: str) -> bool:
    return get_movie(code) is not None or get_series(code) is not None


async def check_subscription(user_id: int) -> bool:
    if is_admin(user_id):
        return True
    try:
        m1 = await bot.get_chat_member(CHANNEL_1, user_id)
        m2 = await bot.get_chat_member(CHANNEL_2, user_id)
        m3 = await bot.get_chat_member(CHANNEL_3_ID, user_id)
        return (
            m1.status not in ("left", "kicked")
            and m2.status not in ("left", "kicked")
            and m3.status not in ("left", "kicked")
        )
    except Exception as e:
        print(f"Obunani tekshirishda xato: {e}")
        return False


def subscription_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 1-kanalga obuna bo'lish", url=f"https://t.me/{CHANNEL_1.lstrip('@')}")],
        [InlineKeyboardButton(text="📢 2-kanalga obuna bo'lish", url=f"https://t.me/{CHANNEL_2.lstrip('@')}")],
        [InlineKeyboardButton(text="📢 3-kanalga obuna bo'lish", url=CHANNEL_3_INVITE_LINK)],
        [InlineKeyboardButton(text="✅ Obunani tekshirish", callback_data="check_sub")]
    ])


def admin_reply_panel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ADD_MOVIE), KeyboardButton(text=BTN_DEL_MOVIE)],
            [KeyboardButton(text=BTN_ADD_SERIES), KeyboardButton(text=BTN_DEL_SERIES)],
            [KeyboardButton(text=BTN_ADD_EPISODE), KeyboardButton(text=BTN_DEL_EPISODE)],
            [KeyboardButton(text=BTN_STATS), KeyboardButton(text=BTN_BROADCAST)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Admin panel"
    )


def user_reply_panel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ORDER)],
            [KeyboardButton(text=BTN_ALL_MOVIES)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Kino yoki serial kodini kiriting..."
    )


def seasons_keyboard(code: str, seasons_count: int) -> InlineKeyboardMarkup:
    rows, row = [], []
    for s in range(1, seasons_count + 1):
        row.append(InlineKeyboardButton(text=f"{s}-mavsum", callback_data=f"season:{code}:{s}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def announce_choice_keyboard(content_type: str, code: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎥 Video bilan", callback_data=f"announce_video:{content_type}:{code}")],
        [InlineKeyboardButton(text="🖼 Rasm bilan", callback_data=f"announce_photo:{content_type}:{code}")],
        [InlineKeyboardButton(text="🚫 Reklama qilinmasin", callback_data="announce_skip")],
    ])


async def send_series_card(chat_id: int, code: str):
    series = get_series(code)
    if not series:
        await bot.send_message(chat_id, "❌ Bunday kodli serial topilmadi.")
        return
    kb = seasons_keyboard(code, series["seasons_count"])
    if series["poster_file_id"]:
        await bot.send_photo(chat_id, series["poster_file_id"], caption=series["info"], parse_mode="HTML", reply_markup=kb)
    else:
        await bot.send_message(chat_id, series["info"], parse_mode="HTML", reply_markup=kb)


async def deliver_content_private(chat_id: int, code: str, user_id: int):
    movie = get_movie(code)
    if movie:
        await bot.send_video(
            chat_id=chat_id,
            video=movie["video_file_id"],
            caption=movie["info"],
            parse_mode="HTML",
            protect_content=False
        )
        return

    series = get_series(code)
    if series:
        await send_series_card(chat_id, code)
        return

    await bot.send_message(chat_id, "❌ Bunday kodli kino yoki serial topilmadi.")


# ============ /start ============
@dp.message(CommandStart(deep_link=True))
async def start_deep_link(message: Message, command: CommandObject):
    add_user(message.from_user.id)
    if not await check_subscription(message.from_user.id):
        await message.answer(
            "🔔 <b>Botdan foydalanish uchun quyidagi kanallarga obuna bo'ling:</b>\n\n"
            "Obuna bo'lgach, pastdagi ✅ tugmasini bosing.",
            reply_markup=subscription_keyboard(), parse_mode="HTML"
        )
        return
    await deliver_content_private(message.chat.id, command.args, message.from_user.id)


@dp.message(CommandStart())
async def start_handler(message: Message):
    add_user(message.from_user.id)
    if not await check_subscription(message.from_user.id):
        await message.answer(
            "🔔 <b>Botdan foydalanish uchun quyidagi kanallarga obuna bo'ling:</b>\n\n"
            "Obuna bo'lgach, pastdagi ✅ tugmasini bosing.",
            reply_markup=subscription_keyboard(), parse_mode="HTML"
        )
        return

    await message.answer(
        "🎬✨ <b>UZFILM BOT</b> ✨📺\n\n"
        "Assalomu alaykum! 👋\n\n"
        "Bu yerda sevimli kino va seriallaringizni tez va qulay tomosha qilishingiz mumkin.\n\n"
        "🔢 Kino yoki serial kodini yuboring (masalan: <code>1001</code>) va tomosha qilishni boshlang!",
        parse_mode="HTML"
    )

    if is_admin(message.from_user.id):
        await message.answer("👑 Admin panel pastda doim ochiq turadi.", reply_markup=admin_reply_panel())
    else:
        await message.answer("Pastdagi tugmalardan ham foydalanishingiz mumkin 👇", reply_markup=user_reply_panel())


@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: CallbackQuery):
    if await check_subscription(callback.from_user.id):
        await callback.message.edit_text("✅ Rahmat! Endi botdan to'liq foydalanishingiz mumkin.\n\n🔢 Kod yuboring (masalan: 1001).")
    else:
        await callback.answer("❌ Siz hali barcha kanallarga obuna bo'lmagansiz!", show_alert=True)


@dp.message(F.text == BTN_ORDER, default_state)
async def order_button(message: Message):
    if not await check_subscription(message.from_user.id):
        await message.answer("🔔 Avval kanallarga obuna bo'ling: /start", reply_markup=subscription_keyboard())
        return
    await message.answer(
        "🎬 Kino/serial buyurtma berish uchun kanalga o'ting:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ O'tish", url=f"https://t.me/{CHANNEL_2.lstrip('@')}")]
        ])
    )


@dp.message(F.text == BTN_ALL_MOVIES, default_state)
async def all_movies_button(message: Message):
    if not await check_subscription(message.from_user.id):
        await message.answer("🔔 Avval kanallarga obuna bo'ling: /start", reply_markup=subscription_keyboard())
        return
    await message.answer(
        "📂 Barcha kino va seriallarni kanalimizdan kuzatib boring:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ Kanalga o'tish", url=f"https://t.me/{CHANNEL_1.lstrip('@')}")]
        ])
    )


# ============ SHAXSIY CHAT: kod orqali kino/serial ============
@dp.message(F.text.regexp(r"^\d+$"), F.chat.type == "private", default_state)
async def get_content_by_code_private(message: Message):
    if not await check_subscription(message.from_user.id):
        await message.answer("🔔 Avval kanallarga obuna bo'ling: /start", reply_markup=subscription_keyboard())
        return
    await deliver_content_private(message.chat.id, message.text.strip(), message.from_user.id)


# ============ GURUH: kod yozilsa - faqat reklama kartochkasi, obuna so'ralmaydi ============
@dp.message(F.text.regexp(r"^\d+$"), F.chat.type.in_({"group", "supergroup"}))
async def get_content_by_code_group(message: Message):
    code = message.text.strip()
    movie = get_movie(code)
    series = get_series(code)

    if not movie and not series:
        return

    poster = movie["poster_file_id"] if movie else series["poster_file_id"]
    info = movie["info"] if movie else series["info"]

    deep_link = f"https://t.me/{BOT_USERNAME}?start={code}"
    share_url = f"https://t.me/share/url?url={deep_link}&text=🎬 {code}-kodli kontentni ko'ring!"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎬 Botda tomosha qilish", url=deep_link)],
        [InlineKeyboardButton(text="📤 Ulashish", url=share_url)]
    ])

    if poster:
        await message.answer_photo(photo=poster, caption=info, parse_mode="HTML", reply_markup=kb)
    else:
        await message.answer(info, parse_mode="HTML", reply_markup=kb)


@dp.callback_query(F.data.startswith("season:"))
async def send_season_episodes(callback: CallbackQuery):
    _, code, season = callback.data.split(":")
    season = int(season)
    episodes = get_episodes(code, season)
    if not episodes:
        await callback.answer("❌ Bu mavsumda hali qismlar yo'q.", show_alert=True)
        return
    await callback.answer(f"📥 {len(episodes)} ta qism yuborilmoqda...")
    await callback.message.answer(f"📺 <b>{season}-mavsum</b> — {len(episodes)} ta qism:", parse_mode="HTML")
    for ep in episodes:
        await callback.message.answer_video(
            video=ep["video_file_id"],
            caption=f"📺 {season}-mavsum | 🎬 {ep['episode_number']}-qism",
            protect_content=False
        )


# ============ /admin , /restart ============
@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Sizda admin huquqi yo'q.")
        return
    await message.answer("👑 <b>Admin panel</b>", reply_markup=admin_reply_panel(), parse_mode="HTML")


@dp.message(Command("restart"))
async def restart_command(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("ℹ️ Hozir hech qanday jarayon ketayotgani yo'q.")
        return
    await state.clear()
    await message.answer("🔄 Joriy jarayon bekor qilindi.")


# ============ ADMIN: KINO QO'SHISH ============
@dp.message(F.text == BTN_ADD_MOVIE, default_state)
async def add_movie_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🎬 <b>KINO QO'SHISH</b>\n\n🔢 Kino kodini kiriting:", parse_mode="HTML")
    await state.set_state(AddMovie.waiting_code)


@dp.message(AddMovie.waiting_code)
async def add_movie_code(message: Message, state: FSMContext):
    code = message.text.strip()
    if code_exists(code):
        await message.answer(f"⚠️ Bu kod ({code}) band. Boshqa kod kiriting:")
        return
    await state.update_data(code=code)
    await message.answer("🎥 Kino videosini yuboring:")
    await state.set_state(AddMovie.waiting_video)


@dp.message(AddMovie.waiting_video, F.video)
async def add_movie_video(message: Message, state: FSMContext):
    try:
        sent = await bot.send_video(chat_id=MOVIE_STORAGE_CHANNEL_ID, video=message.video.file_id)
        storage_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
        return
    await state.update_data(video_file_id=storage_file_id)
    await message.answer("🖼 Endi kino posterini (fon rasmini) yuboring:")
    await state.set_state(AddMovie.waiting_poster)


@dp.message(AddMovie.waiting_video)
async def add_movie_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.message(AddMovie.waiting_poster, F.photo)
async def add_movie_poster(message: Message, state: FSMContext):
    await state.update_data(poster_file_id=message.photo[-1].file_id)
    await message.answer(
        "📝 Endi kino haqida ma'lumot kiriting.\n\n"
        "Masalan:\n🎬 Nomi\n📅 Yili\n🌐 Tili\n🎭 Janri\n⭐ Reytingi"
    )
    await state.set_state(AddMovie.waiting_info)


@dp.message(AddMovie.waiting_poster)
async def add_movie_poster_wrong(message: Message):
    await message.answer("⚠️ Iltimos, rasm (poster) yuboring.")


@dp.message(AddMovie.waiting_info)
async def add_movie_info(message: Message, state: FSMContext):
    data = await state.get_data()
    add_movie(data["code"], data["poster_file_id"], data["video_file_id"], message.text)
    await state.clear()
    await message.answer(f"✅ Kino muvaffaqiyatli saqlandi!\n\n🔢 Kod: <b>{data['code']}</b>", parse_mode="HTML")
    await message.answer("📢 Kanalga qanday e'lon qilaylik?", reply_markup=announce_choice_keyboard("movie", data["code"]))


@dp.message(F.text == BTN_DEL_MOVIE, default_state)
async def delete_movie_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 O'chirmoqchi bo'lgan kino kodini kiriting:")
    await state.set_state(DeleteMovie.waiting_code)


@dp.message(DeleteMovie.waiting_code)
async def delete_movie_code(message: Message, state: FSMContext):
    code = message.text.strip()
    deleted = delete_movie(code)
    await state.clear()
    if deleted:
        await message.answer(f"🗑 Kod <b>{code}</b> bo'yicha kino o'chirildi.", parse_mode="HTML")
    else:
        await message.answer(f"❌ Kod <b>{code}</b> bo'yicha kino topilmadi.", parse_mode="HTML")


# ============ ADMIN: SERIAL QO'SHISH ============
@dp.message(F.text == BTN_ADD_SERIES, default_state)
async def add_series_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("📺 <b>SERIAL QO'SHISH</b>\n\n🔢 Serial kodini kiriting:", parse_mode="HTML")
    await state.set_state(AddSeries.waiting_code)


@dp.message(AddSeries.waiting_code)
async def add_series_code(message: Message, state: FSMContext):
    code = message.text.strip()
    if code_exists(code):
        await message.answer(f"⚠️ Bu kod ({code}) band. Boshqa kod kiriting:")
        return
    await state.update_data(code=code)
    await message.answer("📅 Nechta mavsum bor? (raqam kiriting)")
    await state.set_state(AddSeries.waiting_seasons_count)


@dp.message(AddSeries.waiting_seasons_count)
async def add_series_seasons_count(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    seasons_count = int(message.text.strip())
    if seasons_count < 1:
        await message.answer("⚠️ Kamida 1 ta mavsum bo'lishi kerak.")
        return
    await state.update_data(seasons_count=seasons_count, current_season=1)
    await message.answer("🎬 <b>1-mavsum</b> uchun nechta qism bor?", parse_mode="HTML")
    await state.set_state(AddSeries.waiting_episodes_count)


@dp.message(AddSeries.waiting_episodes_count)
async def add_series_episodes_count(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    episodes_count = int(message.text.strip())
    if episodes_count < 1:
        await message.answer("⚠️ Kamida 1 ta qism bo'lishi kerak.")
        return
    data = await state.get_data()
    season = data["current_season"]
    await state.update_data(episodes_total=episodes_count, current_episode=1)
    await message.answer(
        f"🎥 Jami <b>{episodes_count}</b> ta qism bor ekan.\n\n"
        f"Endi <b>{season}-mavsum</b>ning barcha video qismlarini birin-ketin yuboring:",
        parse_mode="HTML"
    )
    await state.set_state(AddSeries.waiting_episode_video)


@dp.message(AddSeries.waiting_episode_video, F.video)
async def add_series_episode_video(message: Message, state: FSMContext):
    data = await state.get_data()
    code, season, episode = data["code"], data["current_season"], data["current_episode"]
    episodes_total, seasons_total = data["episodes_total"], data["seasons_count"]

    try:
        sent = await bot.send_video(chat_id=SERIES_STORAGE_CHANNEL_ID, video=message.video.file_id)
        storage_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Videoni saqlash kanaliga yuborib bo'lmadi.\n\nXato: {e}")
        return

    add_episode(code, season, episode, storage_file_id)

    if episode < episodes_total:
        await state.update_data(current_episode=episode + 1)
        await message.answer(f"✅ {episode}-qism qabul qilindi ({episode}/{episodes_total})")
        return

    if season < seasons_total:
        next_season = season + 1
        await state.update_data(current_season=next_season)
        await message.answer(
            f"✅ {season}-mavsum to'liq saqlandi ({episodes_total} ta qism).\n\n"
            f"🎬 <b>{next_season}-mavsum</b> uchun nechta qism bor?",
            parse_mode="HTML"
        )
        await state.set_state(AddSeries.waiting_episodes_count)
        return

    await message.answer(
        f"✅ {season}-mavsum to'liq saqlandi. Barcha mavsumlar yuklandi!\n\n"
        "🖼 Endi serial posterini (fon rasmini) yuboring:"
    )
    await state.set_state(AddSeries.waiting_poster)


@dp.message(AddSeries.waiting_episode_video)
async def add_series_episode_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.message(AddSeries.waiting_poster, F.photo)
async def add_series_poster(message: Message, state: FSMContext):
    await state.update_data(poster_file_id=message.photo[-1].file_id)
    await message.answer(
        "📝 Endi serial haqida ma'lumot kiriting.\n\n"
        "Masalan:\n🎬 Nomi\n📅 Yili\n🌐 Tili\n🎭 Janri\n⭐ Reytingi"
    )
    await state.set_state(AddSeries.waiting_info)


@dp.message(AddSeries.waiting_poster)
async def add_series_poster_wrong(message: Message):
    await message.answer("⚠️ Iltimos, rasm (poster) yuboring.")


@dp.message(AddSeries.waiting_info)
async def add_series_info(message: Message, state: FSMContext):
    data = await state.get_data()
    add_series(data["code"], data["poster_file_id"], message.text, data["seasons_count"])
    await state.clear()
    await message.answer(f"✅ Serial muvaffaqiyatli saqlandi!\n\n🔢 Kod: <b>{data['code']}</b>", parse_mode="HTML")
    await message.answer("📢 Kanalga qanday e'lon qilaylik?", reply_markup=announce_choice_keyboard("series", data["code"]))


@dp.message(F.text == BTN_DEL_SERIES, default_state)
async def delete_series_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 O'chirmoqchi bo'lgan serialning kodini kiriting:")
    await state.set_state(DeleteSeries.waiting_code)


@dp.message(DeleteSeries.waiting_code)
async def delete_series_code(message: Message, state: FSMContext):
    code = message.text.strip()
    deleted = delete_series(code)
    await state.clear()
    if deleted:
        await message.answer(f"🗑 Kod <b>{code}</b> bo'yicha serial o'chirildi.", parse_mode="HTML")
    else:
        await message.answer(f"❌ Kod <b>{code}</b> bo'yicha serial topilmadi.", parse_mode="HTML")


# ============ ADMIN: QISM QO'SHISH / O'CHIRISH ============
@dp.message(F.text == BTN_ADD_EPISODE, default_state)
async def add_episode_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 Qaysi serialga qism qo'shmoqchisiz? Serial kodini kiriting:")
    await state.set_state(AddEpisode.waiting_code)


@dp.message(AddEpisode.waiting_code)
async def add_episode_code(message: Message, state: FSMContext):
    code = message.text.strip()
    series = get_series(code)
    if not series:
        await message.answer(f"❌ Bu kodli ({code}) serial topilmadi. Boshqa kod kiriting:")
        return
    await state.update_data(code=code, seasons_count=series["seasons_count"])
    await message.answer(f"📅 Qaysi mavsumga? (1 dan {series['seasons_count']} gacha):")
    await state.set_state(AddEpisode.waiting_season)


@dp.message(AddEpisode.waiting_season)
async def add_episode_season(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    season = int(message.text.strip())
    data = await state.get_data()
    if season < 1 or season > data["seasons_count"]:
        await message.answer(f"⚠️ Mavsum 1 dan {data['seasons_count']} gacha bo'lishi kerak. Qayta kiriting:")
        return
    next_ep = get_next_episode_number(data["code"], season)
    await state.update_data(season=season)
    await message.answer(f"🎥 <b>{season}-mavsum, {next_ep}-qism</b> sifatida qo'shiladi. Videoni yuboring:", parse_mode="HTML")
    await state.set_state(AddEpisode.waiting_video)


@dp.message(AddEpisode.waiting_video, F.video)
async def add_episode_video(message: Message, state: FSMContext):
    data = await state.get_data()
    code, season = data["code"], data["season"]
    next_ep = get_next_episode_number(code, season)
    try:
        sent = await bot.send_video(chat_id=SERIES_STORAGE_CHANNEL_ID, video=message.video.file_id)
        storage_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(f"⚠️ Xato: {e}")
        return
    add_episode(code, season, next_ep, storage_file_id)
    await message.answer(
        f"✅ <b>{season}-mavsum, {next_ep}-qism</b> qo'shildi!\n\n"
        "Yana qism qo'shish uchun video yuboring, yoki /restart bosing.",
        parse_mode="HTML"
    )


@dp.message(AddEpisode.waiting_video)
async def add_episode_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.message(F.text == BTN_DEL_EPISODE, default_state)
async def delete_episode_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 Qaysi serialdan qism o'chirmoqchisiz? Serial kodini kiriting:")
    await state.set_state(DeleteEpisode.waiting_code)


@dp.message(DeleteEpisode.waiting_code)
async def delete_episode_code(message: Message, state: FSMContext):
    code = message.text.strip()
    series = get_series(code)
    if not series:
        await message.answer(f"❌ Bu kodli ({code}) serial topilmadi. Boshqa kod kiriting:")
        return
    await state.update_data(code=code, seasons_count=series["seasons_count"])
    await message.answer(f"📅 Qaysi mavsumdan? (1 dan {series['seasons_count']} gacha):")
    await state.set_state(DeleteEpisode.waiting_season)


@dp.message(DeleteEpisode.waiting_season)
async def delete_episode_season(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    season = int(message.text.strip())
    data = await state.get_data()
    if season < 1 or season > data["seasons_count"]:
        await message.answer(f"⚠️ Mavsum 1 dan {data['seasons_count']} gacha bo'lishi kerak. Qayta kiriting:")
        return
    episodes = get_episodes(data["code"], season)
    if not episodes:
        await message.answer("❌ Bu mavsumda qismlar yo'q.")
        await state.clear()
        return
    numbers = ", ".join(str(ep["episode_number"]) for ep in episodes)
    await state.update_data(season=season)
    await message.answer(f"🔢 Mavjud qismlar: {numbers}\n\nO'chirmoqchi bo'lgan qism raqamini kiriting:")
    await state.set_state(DeleteEpisode.waiting_episode)


@dp.message(DeleteEpisode.waiting_episode)
async def delete_episode_number(message: Message, state: FSMContext):
    if not message.text.strip().isdigit():
        await message.answer("⚠️ Iltimos, faqat raqam kiriting.")
        return
    episode = int(message.text.strip())
    data = await state.get_data()
    deleted = delete_episode(data["code"], data["season"], episode)
    await state.clear()
    if deleted:
        await message.answer(f"✂️ {data['season']}-mavsum, {episode}-qism o'chirildi.")
    else:
        await message.answer("❌ Bunday qism topilmadi.")


# ============ REKLAMA (E'LON) TANLOVI ============
@dp.callback_query(F.data.startswith("announce_video:"))
async def announce_video_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    _, content_type, code = callback.data.split(":")
    await state.update_data(announce_type=content_type, announce_code=code)
    await state.set_state(AnnouncePromo.waiting_video)
    await callback.message.edit_text("🎥 Qisqacha (reklama) videoni yuboring:")
    await callback.answer()


@dp.message(AnnouncePromo.waiting_video, F.video)
async def announce_video_receive(message: Message, state: FSMContext):
    data = await state.get_data()
    content_type, code = data["announce_type"], data["announce_code"]
    await state.clear()

    item = get_movie(code) if content_type == "movie" else get_series(code)
    if not item:
        await message.answer("❌ Topilmadi.")
        return

    deep_link = f"https://t.me/{BOT_USERNAME}?start={code}"
    label = "Filmni" if content_type == "movie" else "Serialni"
    text_word = "filmni" if content_type == "movie" else "serialni"
    share_url = f"https://t.me/share/url?url={deep_link}&text=🎬 {code}-kodli {text_word} ko'ring!"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎬 {label} tomosha qilish", url=deep_link)],
        [InlineKeyboardButton(text="📤 Ulashish", url=share_url)]
    ])

    try:
        await bot.send_video(
            chat_id=ANNOUNCE_CHANNEL, video=message.video.file_id,
            caption=item["info"], parse_mode="HTML", reply_markup=kb
        )
        await message.answer("✅ Video bilan kanalga e'lon qilindi.")
    except Exception as e:
        await message.answer(f"⚠️ Xato: {e}")


@dp.message(AnnouncePromo.waiting_video)
async def announce_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring.")


@dp.callback_query(F.data.startswith("announce_photo:"))
async def announce_photo(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    _, content_type, code = callback.data.split(":")
    item = get_movie(code) if content_type == "movie" else get_series(code)
    if not item or not item.get("poster_file_id"):
        await callback.answer("❌ Poster topilmadi.", show_alert=True)
        return

    deep_link = f"https://t.me/{BOT_USERNAME}?start={code}"
    label = "Filmni" if content_type == "movie" else "Serialni"
    text_word = "filmni" if content_type == "movie" else "serialni"
    share_url = f"https://t.me/share/url?url={deep_link}&text=🎬 {code}-kodli {text_word} ko'ring!"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎬 {label} tomosha qilish", url=deep_link)],
        [InlineKeyboardButton(text="📤 Ulashish", url=share_url)]
    ])

    try:
        await bot.send_photo(
            chat_id=ANNOUNCE_CHANNEL, photo=item["poster_file_id"],
            caption=item["info"], parse_mode="HTML", reply_markup=kb
        )
        await callback.message.edit_text("✅ Rasm bilan kanalga e'lon qilindi.")
    except Exception as e:
        await callback.message.edit_text(f"⚠️ Xato: {e}")
    await callback.answer()


@dp.callback_query(F.data == "announce_skip")
async def announce_skip(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.edit_text("🚫 Kanalga e'lon qilinmadi.")
    await callback.answer()


# ============ STATISTIKA ============
@dp.message(F.text == BTN_STATS, default_state)
async def panel_stats(message: Message):
    if not is_admin(message.from_user.id):
        return
    movies_total, series_total, users_total = count_movies(), count_series(), count_users()
    try:
        c1 = await bot.get_chat_member_count(CHANNEL_1)
    except Exception:
        c1 = "—"
    try:
        c2 = await bot.get_chat_member_count(CHANNEL_2)
    except Exception:
        c2 = "—"
    await message.answer(
        "📊 <b>Statistika</b>\n\n"
        f"🎬 Filmlar soni: <b>{movies_total}</b>\n"
        f"📺 Seriallar soni: <b>{series_total}</b>\n"
        f"👥 Bot foydalanuvchilari: <b>{users_total}</b>\n"
        f"📢 1-kanal obunachilari: <b>{c1}</b>\n"
        f"📢 2-kanal obunachilari: <b>{c2}</b>",
        parse_mode="HTML"
    )


# ============ REKLAMA (BROADCAST) ============
@dp.message(F.text == BTN_BROADCAST, default_state)
async def broadcast_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("📢 Yubormoqchi bo'lgan xabaringizni yuboring (matn, rasm yoki video).")
    await state.set_state(Broadcast.waiting_content)


@dp.message(Broadcast.waiting_content)
async def broadcast_send(message: Message, state: FSMContext):
    await state.clear()
    users = get_all_users()
    sent_count, failed_count = 0, 0
    status_msg = await message.answer(f"📤 Yuborilmoqda... (0/{len(users)})")

    for i, user_id in enumerate(users, start=1):
        try:
            await message.copy_to(chat_id=user_id)
            sent_count += 1
        except Exception:
            failed_count += 1
            remove_user(user_id)
        if i % 20 == 0:
            await status_msg.edit_text(f"📤 Yuborilmoqda... ({i}/{len(users)})")
            await asyncio.sleep(0.5)

    await status_msg.edit_text(
        f"✅ Reklama yuborildi!\n\n✔️ Muvaffaqiyatli: {sent_count}\n❌ Yuborilmadi: {failed_count}"
    )


# ============ BLOKLANGANLARNI KUZATISH ============
@dp.my_chat_member()
async def track_block_status(event: ChatMemberUpdated):
    if event.chat.type != "private":
        return
    new_status = event.new_chat_member.status
    if new_status == "kicked":
        remove_user(event.chat.id)
    elif new_status == "member":
        add_user(event.chat.id)


async def main():
    global BOT_USERNAME
    init_db()
    me = await bot.get_me()
    BOT_USERNAME = me.username
    print(f"Bot ishga tushdi... @{BOT_USERNAME}")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
