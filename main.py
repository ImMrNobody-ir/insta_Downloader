import asyncio
import logging
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
    InputMediaPhoto,
    InputMediaVideo,
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

import yt_dlp


# ==========================================
#       MRNOBODY INSTAGRAM DOWNLOADER
#              VERSION 1.1.0
#       Built by Reza Yousefi (MrNobody)
# ==========================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

MAX_FILE_SIZE = 48 * 1024 * 1024
MAX_MEDIA = 10
DOWNLOAD_LIMIT = asyncio.Semaphore(3)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger("MrNobody")

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(
        parse_mode=ParseMode.HTML
    )
)

dp = Dispatcher()

user_stats = {}
user_locks = {}


# ==========================================
#                  KEYBOARDS
# ==========================================

def main_keyboard():

    return InlineKeyboardMarkup(
        inline_keyboard=[

            [
                InlineKeyboardButton(
                    text="📥 دانلود محتوا",
                    callback_data="download"
                )
            ],

            [
                InlineKeyboardButton(
                    text="📊 آمار من",
                    callback_data="stats"
                ),

                InlineKeyboardButton(
                    text="ℹ️ راهنما",
                    callback_data="help"
                )
            ],

            [
                InlineKeyboardButton(
                    text="📢 کانال ما",
                    url="https://t.me/Mrnobody_ir"
                )
            ],

            [
                InlineKeyboardButton(
                    text="👨‍💻 پشتیبانی",
                    url="https://t.me/Sup_Nobody"
                )
            ]

        ]
    )


def back_keyboard():

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🏠 منوی اصلی",
                    callback_data="home"
                )
            ]
        ]
    )


# ==========================================
#                    TEXTS
# ==========================================

WELCOME = """
<b>🫥 MRNOBODY DOWNLOADER</b>

━━━━━━━━━━━━━━━━━━━━

سلام {name} عزیز! 👋

به ربات دانلودر اینستاگرام خوش اومدی.

با این ربات می‌تونی محتوای عمومی
اینستاگرام رو با چند کلیک دانلود کنی.

<b>✨ امکانات ربات:</b>

📸 دانلود پست‌ها
🎬 دانلود Reels
🖼 دانلود تصاویر
🎞 دانلود ویدئو
📚 دانلود پست‌های چنداسلایدی
⚡ پردازش همزمان درخواست‌ها

━━━━━━━━━━━━━━━━━━━━

<b>🚀 سریع، ساده و کاربردی</b>

<i>Powered by MrNobody</i>
"""


HELP_TEXT = """
<b>📚 راهنمای استفاده</b>

━━━━━━━━━━━━━━━━━━━━

<b>روش دانلود:</b>

1️⃣ لینک پست یا Reel را کپی کن.
2️⃣ لینک را برای ربات بفرست.
3️⃣ منتظر پردازش بمان.
4️⃣ محتوای دانلودشده را دریافت کن.

━━━━━━━━━━━━━━━━━━━━

<b>فرمت‌های پشتیبانی‌شده:</b>

• Instagram Posts
• Instagram Reels
• Instagram Videos
• Instagram Photos
• Carousel (در صورت پشتیبانی)

⚠️ فقط محتوایی که مجاز به دسترسی
به آن هستی قابل دانلود است.

━━━━━━━━━━━━━━━━━━━━

👨‍💻 Support: @Sup_Nobody
"""


# ==========================================
#               URL VALIDATION
# ==========================================

def validate_instagram_url(url):

    try:

        parsed = urlparse(url.strip())

        if parsed.scheme not in ("http", "https"):
            return False

        hostname = (parsed.hostname or "").lower()

        if hostname not in (
            "instagram.com",
            "www.instagram.com"
        ):
            return False

        path = parsed.path.strip("/")

        if not path:
            return False

        if path.startswith("stories/"):
            return False

        return bool(
            re.match(
                r"^(p|reel|tv)/[A-Za-z0-9_-]+/?$",
                path
            )
        )

    except Exception:

        return False


# ==========================================
#           INSTAGRAM DOWNLOAD ENGINE
# ==========================================

def download_instagram(url, folder):

    output_template = str(
        Path(folder) / "%(id)s.%(ext)s"
    )

    cookie_data = os.getenv(
        "INSTAGRAM_COOKIES",
        ""
    ).strip()

    cookie_path = None

    try:

        # Create temporary cookie file

        if cookie_data:

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                suffix=".txt",
                prefix="mrnobody_cookies_",
                delete=False
            ) as cookie_file:

                cookie_file.write(cookie_data)

                cookie_path = cookie_file.name

        # Download configuration

        options = {

            "outtmpl": output_template,

            "format": "best[ext=mp4]/best",

            "merge_output_format": "mp4",

            "noplaylist": False,

            "ignoreerrors": True,

            "quiet": True,

            "no_warnings": True,

            "max_filesize": MAX_FILE_SIZE,

            "max_downloads": MAX_MEDIA,

            "socket_timeout": 30,

            "retries": 3,

            "fragment_retries": 3,

            "writethumbnail": False,

            "windowsfilenames": True,

        }

        # Enable cookie authentication

        if cookie_path:

            options["cookiefile"] = cookie_path

        # Execute download

        with yt_dlp.YoutubeDL(options) as ydl:

            info = ydl.extract_info(
                url,
                download=True
            )

        # Collect downloaded files

        files = []

        allowed_extensions = {

            ".mp4",
            ".mkv",
            ".webm",
            ".jpg",
            ".jpeg",
            ".png",
            ".webp"

        }

        for file in Path(folder).iterdir():

            if not file.is_file():
                continue

            if file.stat().st_size == 0:
                continue

            if file.stat().st_size > MAX_FILE_SIZE:
                continue

            if file.suffix.lower() in allowed_extensions:

                files.append(file)

        files.sort()

        return info, files

    finally:

        # Remove temporary cookie file

        if cookie_path:

            try:

                os.remove(cookie_path)

            except OSError:

                logger.warning(
                    "Could not remove temporary cookie file."
                )


# ==========================================
#                  START
# ==========================================

@dp.message(CommandStart())
async def start_handler(message: Message):

    await message.answer(
        WELCOME.format(
            name=message.from_user.first_name
        ),
        reply_markup=main_keyboard()
    )


# ==========================================
#                  HELP
# ==========================================

@dp.message(Command("help"))
async def help_handler(message: Message):

    await message.answer(
        HELP_TEXT,
        reply_markup=back_keyboard()
    )


# ==========================================
#                HOME MENU
# ==========================================

@dp.callback_query(F.data == "home")
async def home_handler(callback: CallbackQuery):

    await callback.message.edit_text(
        WELCOME.format(
            name=callback.from_user.first_name
        ),
        reply_markup=main_keyboard()
    )

    await callback.answer()


@dp.callback_query(F.data == "help")
async def help_callback(callback: CallbackQuery):

    await callback.message.edit_text(
        HELP_TEXT,
        reply_markup=back_keyboard()
    )

    await callback.answer()


@dp.callback_query(F.data == "download")
async def download_callback(callback: CallbackQuery):

    await callback.message.edit_text(
        """
<b>📥 بخش دانلود</b>

━━━━━━━━━━━━━━━━━━━━

لینک پست یا Reel اینستاگرام
رو همینجا برام ارسال کن.

⚡ بعد از دریافت لینک، دانلود شروع می‌شه.

━━━━━━━━━━━━━━━━━━━━

<i>MrNobody Downloader</i>
""",
        reply_markup=back_keyboard()
    )

    await callback.answer()


# ==========================================
#                   STATS
# ==========================================

@dp.callback_query(F.data == "stats")
async def stats_callback(callback: CallbackQuery):

    uid = callback.from_user.id

    count = user_stats.get(uid, 0)

    await callback.message.edit_text(
        f"""
<b>📊 آمار حساب شما</b>

━━━━━━━━━━━━━━━━━━━━

👤 نام: {callback.from_user.first_name}

🆔 شناسه: <code>{uid}</code>

📥 دانلودهای موفق: <b>{count}</b>

━━━━━━━━━━━━━━━━━━━━

<i>Powered by MrNobody</i>
""",
        reply_markup=back_keyboard()
    )

    await callback.answer()


# ==========================================
#                SEND MEDIA
# ==========================================

async def send_downloaded_media(message, files):

    for start in range(0, len(files), MAX_MEDIA):

        batch = files[start:start + MAX_MEDIA]

        media = []

        for file in batch:

            uploaded_file = FSInputFile(file)

            ext = file.suffix.lower()

            if ext in (
                ".jpg",
                ".jpeg",
                ".png",
                ".webp"
            ):

                media.append(
                    InputMediaPhoto(
                        media=uploaded_file
                    )
                )

            elif ext in (
                ".mp4",
                ".mkv",
                ".webm"
            ):

                media.append(
                    InputMediaVideo(
                        media=uploaded_file
                    )
                )

        if not media:
            continue

        # Single file

        if len(media) == 1:

            item = media[0]

            if isinstance(item, InputMediaPhoto):

                await message.answer_photo(
                    photo=item.media,
                    caption="🫥 <b>Downloaded by MrNobody</b>"
                )

            else:

                await message.answer_video(
                    video=item.media,
                    caption="🫥 <b>Downloaded by MrNobody</b>"
                )

        # Multiple files

        else:

            await message.answer_media_group(
                media=media
            )

        await asyncio.sleep(0.5)


# ==========================================
#               DOWNLOAD HANDLER
# ==========================================

@dp.message(F.text)
async def download_handler(message: Message):

    url = message.text.strip()

    if not validate_instagram_url(url):

        await message.answer(
            """
❌ <b>لینک نامعتبر است!</b>

لطفاً یک لینک معتبر از پست یا Reel
اینستاگرام ارسال کن.

مثال:

<code>https://www.instagram.com/reel/...</code>
""",
            reply_markup=main_keyboard()
        )

        return

    uid = message.from_user.id

    if uid not in user_locks:

        user_locks[uid] = asyncio.Lock()

    if user_locks[uid].locked():

        await message.answer(
            "⏳ درخواست قبلی شما هنوز در حال پردازش است."
        )

        return

    async with user_locks[uid]:

        status = await message.answer(
            """
⚡ <b>درخواست دریافت شد!</b>

━━━━━━━━━━━━━━━━━━━━

🔍 در حال بررسی لینک...

<i>Please wait...</i>
"""
        )

        try:

            async with DOWNLOAD_LIMIT:

                await status.edit_text(
                    """
📥 <b>در حال دانلود محتوا...</b>

━━━━━━━━━━━━━━━━━━━━

⚡ موتور دانلود فعال شد.

🔄 لطفاً صبر کن...
"""
                )

                with tempfile.TemporaryDirectory(
                    prefix="mrnobody_"
                ) as folder:

                    info, files = await asyncio.to_thread(
                        download_instagram,
                        url,
                        folder
                    )

                    if not files:

                        await status.edit_text(
                            """
❌ <b>دانلود ناموفق بود!</b>

دلایل احتمالی:

• محتوا خصوصی یا حذف شده است.
• دسترسی اینستاگرام محدود شده است.
• کوکی نامعتبر یا منقضی شده است.
• نسخه yt-dlp نیاز به به‌روزرسانی دارد.
• حجم فایل از محدودیت مجاز بیشتر است.

لطفاً بعداً دوباره تلاش کن.
""",
                            reply_markup=main_keyboard()
                        )

                        return

                    await status.edit_text(
                        f"""
✅ <b>دانلود انجام شد!</b>

━━━━━━━━━━━━━━━━━━━━

📦 تعداد فایل‌ها: {len(files)}

📤 در حال ارسال به تلگرام...

<i>MrNobody Downloader</i>
"""
                    )

                    await send_downloaded_media(
                        message,
                        files
                    )

                    user_stats[uid] = (
                        user_stats.get(uid, 0) + 1
                    )

                    await status.edit_text(
                        """
🎉 <b>عملیات با موفقیت انجام شد!</b>

━━━━━━━━━━━━━━━━━━━━

تمام فایل‌های قابل ارسال
برای شما ارسال شدند.

🫥 Powered by <b>MrNobody</b>
""",
                        reply_markup=main_keyboard()
                    )

                    logger.info(
                        "Successful download | User: %s | Files: %s",
                        uid,
                        len(files)
                    )

        except Exception:

            logger.exception(
                "Download error | User: %s",
                uid
            )

            await status.edit_text(
                """
⚠️ <b>خطایی هنگام دانلود رخ داد.</b>

لطفاً کمی بعد دوباره تلاش کن.

در صورت تکرار مشکل با پشتیبانی تماس بگیر.

👨‍💻 @Sup_Nobody
""",
                reply_markup=main_keyboard()
            )


# ==========================================
#                    MAIN
# ==========================================

async def main():

    if not BOT_TOKEN:

        raise ValueError(
            "BOT_TOKEN environment variable is missing!"
        )

    logger.info(
        "MrNobody Instagram Downloader is starting..."
    )

    await bot.delete_webhook(
        drop_pending_updates=True
    )

    await dp.start_polling(
        bot,
        allowed_updates=dp.resolve_used_update_types()
    )


if __name__ == "__main__":

    try:

        asyncio.run(main())

    except KeyboardInterrupt:

        logger.info(
            "MrNobody Downloader stopped."
        )
