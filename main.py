import asyncio
import os
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery,
    ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import default_state

from db import init_db, add_movie, get_movie, delete_movie, count_movies, add_user, get_all_users, count_users

# .env faylidan tokenni o'qiymiz
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# ============ SOZLAMALAR ============
CHANNEL_USERNAME = "@httpts_uzfilm"
GROUP_USERNAME = "@UZFILMu999"
INSTAGRAM_URL = "https://www.instagram.com/uzfilm52"

# Faqat shu ID admin panelga kira oladi
ADMIN_IDS = [8468558516]

# Videolarni doimiy saqlash uchun maxfiy kanal (file_id shu yerdan olinadi)
STORAGE_CHANNEL_ID = -1004476807027
# =====================================


# ============ ADMIN UCHUN HOLATLAR (FSM) ============
class AddMovie(StatesGroup):
    waiting_code = State()
    waiting_video = State()
    waiting_info = State()


class DeleteMovie(StatesGroup):
    waiting_code = State()


class Broadcast(StatesGroup):
    waiting_content = State()


class AnnouncePoster(StatesGroup):
    waiting_photo = State()
# =====================================================


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


async def build_stats_text() -> str:
    """Statistika matnini tayyorlaydi: bazadagi va Telegram'dagi haqiqiy sonlar"""
    movies_total = count_movies()
    users_total = count_users()

    try:
        channel_count = await bot.get_chat_member_count(CHANNEL_USERNAME)
    except Exception:
        channel_count = "—"

    try:
        group_count = await bot.get_chat_member_count(GROUP_USERNAME)
    except Exception:
        group_count = "—"

    return (
        "📊 <b>Statistika</b>\n\n"
        f"🎬 Filmlar soni: <b>{movies_total}</b>\n"
        f"👥 Bot foydalanuvchilari (bazada): <b>{users_total}</b>\n"
        f"📢 Kanal obunachilari: <b>{channel_count}</b>\n"
        f"👥 Guruh a'zolari: <b>{group_count}</b>"
    )


async def check_subscription(user_id: int) -> bool:
    """Foydalanuvchi kanal va guruhga obuna bo'lganini tekshiradi. Admin har doim ruxsat etiladi."""
    if is_admin(user_id):
        return True
    try:
        channel_member = await bot.get_chat_member(CHANNEL_USERNAME, user_id)
        group_member = await bot.get_chat_member(GROUP_USERNAME, user_id)
        channel_ok = channel_member.status not in ("left", "kicked")
        group_ok = group_member.status not in ("left", "kicked")
        return channel_ok and group_ok
    except Exception as e:
        print(f"Obunani tekshirishda xato: {e}")
        return False


def subscription_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Kanalga obuna bo'lish", url=f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}")],
        [InlineKeyboardButton(text="👥 Guruhga qo'shilish", url=f"https://t.me/{GROUP_USERNAME.lstrip('@')}")],
        [InlineKeyboardButton(text="📸 Instagram'ga obuna bo'lish", url=INSTAGRAM_URL)],
        [InlineKeyboardButton(text="✅ Obunani tekshirish", callback_data="check_sub")]
    ])


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎬 Kino buyurtma berish", url=f"https://t.me/{GROUP_USERNAME.lstrip('@')}")],
        [InlineKeyboardButton(text="📂 Barcha kinolar", url=f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}")],
    ])


# Oddiy foydalanuvchi uchun pastda doim turadigan doimiy panel
def user_reply_panel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎬 Kino buyurtma berish")],
            [KeyboardButton(text="📂 Barcha kinolar")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Kino kodini kiriting..."
    )


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Kino qo'shish", callback_data="admin_add")],
        [InlineKeyboardButton(text="🗑 Kino o'chirish", callback_data="admin_delete")],
        [InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stats")],
        [InlineKeyboardButton(text="📢 Reklama yuborish", callback_data="admin_broadcast")],
    ])


# Admin uchun pastda doim turadigan doimiy panel (/admin yozish shart emas)
def admin_reply_panel() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="➕ Kino qo'shish"), KeyboardButton(text="🗑 Kino o'chirish")],
            [KeyboardButton(text="📊 Statistika"), KeyboardButton(text="📢 Reklama yuborish")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Admin panel"
    )


# ============ ODDIY FOYDALANUVCHI ============
@dp.message(CommandStart())
async def start_handler(message: Message):
    add_user(message.from_user.id)

    is_subscribed = await check_subscription(message.from_user.id)

    if not is_subscribed:
        await message.answer(
            "🔔 <b>Botdan foydalanish uchun quyidagilarga obuna bo'ling:</b>\n\n"
            "Obuna bo'lgach, pastdagi ✅ tugmasini bosing.",
            reply_markup=subscription_keyboard(),
            parse_mode="HTML"
        )
        return

    await message.answer(
        "🎬 <b>UZFILM BOT</b>\n\n"
        "Assalomu alaykum! 👋\n"
        "Kino kodini yuboring (masalan: 1001) yoki pastdagi tugmalardan foydalaning.",
        reply_markup=user_reply_panel(),
        parse_mode="HTML"
    )

    # Agar admin bo'lsa - pastda doimiy admin panel ham chiqadi
    if is_admin(message.from_user.id):
        await message.answer(
            "👑 Admin panel pastda doim ochiq turadi.",
            reply_markup=admin_reply_panel()
        )


@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: CallbackQuery):
    is_subscribed = await check_subscription(callback.from_user.id)

    if is_subscribed:
        await callback.message.edit_text(
            "🎬 <b>UZFILM BOT</b>\n\n✅ Rahmat! Endi botdan to'liq foydalanishingiz mumkin.\n\n"
            "Kino kodini yuboring (masalan: 1001).",
            parse_mode="HTML"
        )
        await callback.message.answer(
            "Pastdagi tugmalardan ham foydalanishingiz mumkin 👇",
            reply_markup=user_reply_panel()
        )
    else:
        await callback.answer("❌ Siz hali barcha joylarga obuna bo'lmagansiz!", show_alert=True)


# Foydalanuvchi "Kino buyurtma berish" tugmasini bossa - guruh havolasi chiqadi
@dp.message(F.text == "🎬 Kino buyurtma berish", default_state)
async def order_movie_button(message: Message):
    is_subscribed = await check_subscription(message.from_user.id)
    if not is_subscribed:
        await message.answer("🔔 Avval kanal va guruhga obuna bo'ling: /start", reply_markup=subscription_keyboard())
        return
    await message.answer(
        "🎬 Kino buyurtma berish uchun guruhga o'ting va xabar qoldiring:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ Guruhga o'tish", url=f"https://t.me/{GROUP_USERNAME.lstrip('@')}")]
        ])
    )


# Foydalanuvchi "Barcha kinolar" tugmasini bossa - kanal havolasi chiqadi
@dp.message(F.text == "📂 Barcha kinolar", default_state)
async def all_movies_button(message: Message):
    is_subscribed = await check_subscription(message.from_user.id)
    if not is_subscribed:
        await message.answer("🔔 Avval kanal va guruhga obuna bo'ling: /start", reply_markup=subscription_keyboard())
        return
    await message.answer(
        "📂 Barcha kinolarni kanalimizdan tomosha qiling:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ Kanalga o'tish", url=f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}")]
        ])
    )


# Foydalanuvchi shunchaki raqam (kino kodi) yozsa - filmni topib beradi
# default_state - faqat foydalanuvchi hech qanday jarayonda (masalan admin qo'shish) bo'lmasa ishlaydi
@dp.message(F.text.regexp(r"^\d+$"), default_state)
async def get_movie_by_code(message: Message):
    is_subscribed = await check_subscription(message.from_user.id)
    if not is_subscribed:
        await message.answer("🔔 Avval kanal va guruhga obuna bo'ling: /start", reply_markup=subscription_keyboard())
        return

    movie = get_movie(message.text.strip())
    if movie:
        await message.answer_video(
            video=movie["video_file_id"],
            caption=movie["info"],
            parse_mode="HTML",
            protect_content=not is_admin(message.from_user.id)
        )
    else:
        await message.answer("❌ Bunday kodli film topilmadi.")


# ============ ADMIN PANEL ============
@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Sizda admin huquqi yo'q.")
        return

    await message.answer(
        "👑 <b>UZFILM ADMIN PANEL</b>",
        reply_markup=admin_menu_keyboard(),
        parse_mode="HTML"
    )


@dp.message(Command("restart"))
async def restart_command(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("ℹ️ Hozir hech qanday jarayon ketayotgani yo'q.")
        return
    await state.clear()
    await message.answer("🔄 Joriy jarayon (kino qo'shish/o'chirish) bekor qilindi.")


@dp.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.answer(await build_stats_text(), parse_mode="HTML")
    await callback.answer()


# ============ DOIMIY PANEL TUGMALARI (reply keyboard, /admin shart emas) ============
@dp.message(F.text == "➕ Kino qo'shish", default_state)
async def panel_add(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 Kino kodini kiriting (masalan: 1001):")
    await state.set_state(AddMovie.waiting_code)


@dp.message(F.text == "🗑 Kino o'chirish", default_state)
async def panel_delete(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🔢 O'chirmoqchi bo'lgan filmning kodini kiriting:")
    await state.set_state(DeleteMovie.waiting_code)


@dp.message(F.text == "📊 Statistika", default_state)
async def panel_stats(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(await build_stats_text(), parse_mode="HTML")


@dp.message(F.text == "📢 Reklama yuborish", default_state)
async def panel_broadcast_start(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        "📢 Yubormoqchi bo'lgan xabaringizni yuboring.\n\n"
        "Matn, rasm yoki video bo'lishi mumkin — barcha foydalanuvchilarga xuddi shunday yuboriladi."
    )
    await state.set_state(Broadcast.waiting_content)


@dp.message(Broadcast.waiting_content)
async def panel_broadcast_send(message: Message, state: FSMContext):
    await state.clear()
    users = get_all_users()

    sent_count = 0
    failed_count = 0

    status_msg = await message.answer(f"📤 Yuborilmoqda... (0/{len(users)})")

    for i, user_id in enumerate(users, start=1):
        try:
            await message.copy_to(chat_id=user_id)
            sent_count += 1
        except Exception:
            failed_count += 1

        # Har 20 ta foydalanuvchidan keyin holatni yangilaymiz va biroz kutamiz
        if i % 20 == 0:
            await status_msg.edit_text(f"📤 Yuborilmoqda... ({i}/{len(users)})")
            await asyncio.sleep(0.5)

    await status_msg.edit_text(
        f"✅ Reklama yuborildi!\n\n"
        f"✔️ Muvaffaqiyatli: {sent_count}\n"
        f"❌ Yuborilmadi (bot bloklangan bo'lishi mumkin): {failed_count}"
    )


@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_callback(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.answer(
        "📢 Yubormoqchi bo'lgan xabaringizni yuboring.\n\n"
        "Matn, rasm yoki video bo'lishi mumkin — barcha foydalanuvchilarga xuddi shunday yuboriladi."
    )
    await state.set_state(Broadcast.waiting_content)
    await callback.answer()


# --- Kino qo'shish jarayoni (FSM) ---
@dp.callback_query(F.data == "admin_add")
async def admin_add_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.answer("🔢 Kino kodini kiriting (masalan: 1001):")
    await state.set_state(AddMovie.waiting_code)
    await callback.answer()


@dp.message(AddMovie.waiting_code)
async def admin_add_code(message: Message, state: FSMContext):
    code = message.text.strip()
    existing = get_movie(code)
    if existing:
        await message.answer(
            f"⚠️ Bu kod ({code}) band — bu kodda allaqachon film bor.\n\n"
            "🔢 Iltimos, boshqa kod kiriting:"
        )
        return  # state hali ham waiting_code - qayta urinish uchun

    await message.answer("🎥 Endi filmni (video) yuboring:")
    await state.update_data(code=code)
    await state.set_state(AddMovie.waiting_video)


@dp.message(AddMovie.waiting_video, F.video)
async def admin_add_video(message: Message, state: FSMContext):
    # Videoni maxfiy saqlash kanaliga yuboramiz - shu yerdagi file_id doimiy ishlaydi
    try:
        sent = await bot.send_video(
            chat_id=STORAGE_CHANNEL_ID,
            video=message.video.file_id
        )
        storage_file_id = sent.video.file_id
    except Exception as e:
        await message.answer(
            "⚠️ Videoni saqlash kanaliga yuborib bo'lmadi. "
            "Bot kanalga admin qilib qo'shilganini va kanal ID to'g'riligini tekshiring.\n\n"
            f"Xato: {e}"
        )
        return

    await state.update_data(video_file_id=storage_file_id)
    await message.answer(
        "📝 Endi film haqida ma'lumot kiriting.\n\n"
        "Masalan:\n"
        "🎬 Temir odam 1\n"
        "📅 2008\n"
        "🌐 O'zbek tilida\n"
        "🎭 Fantastika | Jangari\n"
        "⭐ 7.9/10"
    )
    await state.set_state(AddMovie.waiting_info)


@dp.message(AddMovie.waiting_video)
async def admin_add_video_wrong(message: Message):
    await message.answer("⚠️ Iltimos, video fayl yuboring (rasm yoki matn emas).")


@dp.message(AddMovie.waiting_info)
async def admin_add_info(message: Message, state: FSMContext):
    data = await state.get_data()
    code = data["code"]
    video_file_id = data["video_file_id"]
    info = message.text

    add_movie(code, video_file_id, info)
    await state.clear()

    await message.answer(
        f"✅ Film muvaffaqiyatli saqlandi!\n\n🔢 Kod: <b>{code}</b>",
        parse_mode="HTML"
    )

    await message.answer(
        "📢 Kanalga qanday e'lon qilaylik?",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎬 Video sifatida", callback_data=f"announce_video:{code}")],
            [InlineKeyboardButton(text="🖼 Rasm (poster) sifatida", callback_data=f"announce_photo:{code}")],
            [InlineKeyboardButton(text="🚫 E'lon qilinmasin", callback_data="announce_skip")],
        ])
    )


@dp.callback_query(F.data.startswith("announce_video:"))
async def announce_as_video(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    code = callback.data.split(":", 1)[1]
    movie = get_movie(code)
    if not movie:
        await callback.answer("❌ Film topilmadi.", show_alert=True)
        return
    try:
        await bot.send_video(
            chat_id=CHANNEL_USERNAME,
            video=movie["video_file_id"],
            caption=movie["info"],
            parse_mode="HTML"
        )
        await callback.message.edit_text("✅ Kanalga video sifatida e'lon qilindi.")
    except Exception as e:
        await callback.message.edit_text(f"⚠️ Xato: {e}")
    await callback.answer()


@dp.callback_query(F.data.startswith("announce_photo:"))
async def announce_as_photo_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    code = callback.data.split(":", 1)[1]
    await state.update_data(announce_code=code)
    await state.set_state(AnnouncePoster.waiting_photo)
    await callback.message.edit_text("🖼 Poster rasmini (fon rasmini) yuboring:")
    await callback.answer()


@dp.message(AnnouncePoster.waiting_photo, F.photo)
async def announce_as_photo_receive(message: Message, state: FSMContext):
    data = await state.get_data()
    code = data["announce_code"]
    movie = get_movie(code)
    await state.clear()

    if not movie:
        await message.answer("❌ Film topilmadi.")
        return

    try:
        await bot.send_photo(
            chat_id=CHANNEL_USERNAME,
            photo=message.photo[-1].file_id,
            caption=movie["info"],
            parse_mode="HTML"
        )
        await message.answer("✅ Kanalga rasm bilan e'lon qilindi.")
    except Exception as e:
        await message.answer(f"⚠️ Xato: {e}")


@dp.message(AnnouncePoster.waiting_photo)
async def announce_as_photo_wrong(message: Message):
    await message.answer("⚠️ Iltimos, rasm (poster) yuboring.")


@dp.callback_query(F.data == "announce_skip")
async def announce_skip(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.edit_text("🚫 Kanalga e'lon qilinmadi.")
    await callback.answer()


# --- Kino o'chirish jarayoni (FSM) ---
@dp.callback_query(F.data == "admin_delete")
async def admin_delete_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return
    await callback.message.answer("🔢 O'chirmoqchi bo'lgan filmning kodini kiriting:")
    await state.set_state(DeleteMovie.waiting_code)
    await callback.answer()


@dp.message(DeleteMovie.waiting_code)
async def admin_delete_code(message: Message, state: FSMContext):
    code = message.text.strip()
    deleted = delete_movie(code)
    await state.clear()

    if deleted:
        await message.answer(f"🗑 Kod <b>{code}</b> bo'yicha film o'chirildi.", parse_mode="HTML")
    else:
        await message.answer(f"❌ Kod <b>{code}</b> bo'yicha film topilmadi.", parse_mode="HTML")


async def main():
    init_db()
    print("Bot ishga tushdi...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
