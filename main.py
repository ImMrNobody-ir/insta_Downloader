import asyncio
import json
import logging
import os
import re
import tempfile
import shutil

from pathlib import Path
from urllib.parse import urlparse
from contextlib import suppress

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


# =====================================================
# CONFIG
# =====================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
INSTAGRAM_COOKIES = os.getenv("INSTAGRAM_COOKIES", "")

MAX_FILE_SIZE = 48 * 1024 * 1024
MAX_MEDIA = 10

DOWNLOAD_LIMIT = asyncio.Semaphore(3)

BASE_DIR = Path(__file__).parent
DOWNLOAD_DIR = BASE_DIR / "downloads"

DOWNLOAD_DIR.mkdir(exist_ok=True)

CHANNEL_USERNAME = "MrNobody_ir"
SUPPORT_USERNAME = "Sup_Nobody"

BOT_VERSION = "2.0.0"


# =====================================================
# LOGGING
# =====================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("MrNobody")


# =====================================================
# BOT
# =====================================================

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(
        parse_mode=ParseMode.HTML
    )
)

dp = Dispatcher()

user_locks = {}

stats = {
    "downloads": 0,
    "users": set()
}


# =====================================================
# KEYBOARDS
# =====================================================

def main_keyboard():

    return InlineKeyboardMarkup(
        inline_keyboard=[

            [
                InlineKeyboardButton(
                    text="📥 دانلود از اینستاگرام",
                    callback_data="download"
                )
            ],

            [
                InlineKeyboardButton(
                    text="📊 آمار ربات",
                    callback_data="stats"
                ),

                InlineKeyboardButton(
                    text="📚 راهنما",
                    callback_data="help"
                )
            ],

            [
                InlineKeyboardButton(
                    text="📢 کانال",
                    url=f"https://t.me/{CHANNEL_USERNAME}"
                ),

                InlineKeyboardButton(
                    text="💬 پشتیبانی",
                    url=f"https://t.me/{SUPPORT_USERNAME}"
                )
            ]

        ]
    )


def back_keyboard():

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔙 بازگشت",
                    callback_data="home"
                )
            ]
        ]
    )


# =====================================================
# COOKIE NORMALIZER
# =====================================================

def normalize_netscape_cookies(cookie_data: str) -> str:

    if not cookie_data:
        raise ValueError("Instagram cookies are not configured.")

    cookie_data = cookie_data.strip()

    # Cookie-Editor JSON support
    if cookie_data.startswith("["):

        try:
            cookies = json.loads(cookie_data)

        except json.JSONDecodeError:
            raise ValueError("Invalid cookie JSON.")

        lines = [
            "# Netscape HTTP Cookie File"
        ]

        for cookie in cookies:

            domain = cookie.get("domain", "")
            path = cookie.get("path", "/")

            secure = (
                "TRUE"
                if cookie.get("secure", False)
                else "FALSE"
            )

            expiration = cookie.get(
                "expirationDate",
                cookie.get("expires", 0)
            )

            if expiration is None or expiration < 0:
                expiration = 0

            name = cookie.get("name", "")
            value = cookie.get("value", "")

            if not domain or not name:
                continue

            include_subdomains = (
                "TRUE"
                if domain.startswith(".")
                else "FALSE"
            )

            if cookie.get("httpOnly", False):
                domain = "#HttpOnly_" + domain

            line = "\t".join([
                domain,
                include_subdomains,
                path,
                secure,
                str(int(expiration)),
                name,
                value
            ])

            lines.append(line)

        return "\n".join(lines) + "\n"

    # Netscape format support
    lines = [
        "# Netscape HTTP Cookie File"
    ]

    for line_number, raw_line in enumerate(
        cookie_data.splitlines(),
        1
    ):

        line = raw_line.strip()

        if not line:
            continue

        if line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue

        # First try tab-separated format
        parts = line.split("\t")

        # Handle space-separated exports
        if len(parts) != 7:
            parts = re.split(r"\s+", line, maxsplit=6)

        if len(parts) != 7:

            raise ValueError(
                f"Invalid Netscape cookie entry at line {line_number}"
            )

        domain, include_subdomains, path, secure, expiration, name, value = parts

        if not domain or not name:
            continue

        if include_subdomains.upper() not in ("TRUE", "FALSE"):
            raise ValueError(
                f"Invalid cookie domain flag at line {line_number}"
            )

        if secure.upper() not in ("TRUE", "FALSE"):
            raise ValueError(
                f"Invalid cookie secure flag at line {line_number}"
            )

        lines.append(
            "\t".join([
                domain,
                include_subdomains.upper(),
                path,
                secure.upper(),
                expiration,
                name,
                value
            ])
        )

    if len(lines) < 2:
        raise ValueError("No valid Instagram cookies found.")

    return "\n".join(lines) + "\n"


# =====================================================
# URL VALIDATION
# =====================================================

def validate_instagram_url(url: str):

    try:

        parsed = urlparse(url.strip())

        if parsed.scheme not in ("http", "https"):
            return False

        if parsed.hostname not in (
            "instagram.com",
            "www.instagram.com"
        ):
            return False

        valid_paths = (
            "/p/",
            "/reel/",
            "/tv/"
        )

        return parsed.path.startswith(valid_paths)

    except Exception:
        return False


# =====================================================
# DOWNLOAD ENGINE
# =====================================================

def download_instagram(url: str, folder: str):

    cookie_file = None

    try:

        if not INSTAGRAM_COOKIES:
            raise ValueError(
                "Instagram cookies are not configured."
            )

        normalized = normalize_netscape_cookies(
            INSTAGRAM_COOKIES
        )

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".txt",
            encoding="utf-8",
            delete=False
        ) as file:

            file.write(normalized)
            cookie_file = file.name

        output_template = os.path.join(
            folder,
            "%(title).80s_%(id)s.%(ext)s"
        )

        options = {

            "cookiefile": cookie_file,

            "outtmpl": output_template,

            "format": "best[ext=mp4]/best",

            "merge_output_format": "mp4",

            "noplaylist": False,

            "ignoreerrors": False,

            "quiet": True,

            "no_warnings": True,

            "max_filesize": MAX_FILE_SIZE,

            "socket_timeout": 30,

            "retries": 3,

            "fragment_retries": 3,

            "noprogress": True,

            "restrictfilenames": True,

        }

        with yt_dlp.YoutubeDL(options) as ydl:

            info = ydl.extract_info(
                url,
                download=True
            )

        if not info:
            raise ValueError("No media information returned.")

        files = []

        for path in Path(folder).iterdir():

            if not path.is_file():
                continue

            if path.suffix.lower() not in (
                ".mp4",
                ".mkv",
                ".webm",
                ".jpg",
                ".jpeg",
                ".png",
                ".webp"
            ):
                continue

            if path.stat().st_size > MAX_FILE_SIZE:
                continue

            files.append(str(path))

        if not files:
            raise ValueError(
                "No downloadable media found."
            )

        return info, files[:MAX_MEDIA]

    finally:

        if cookie_file:

            with suppress(Exception):
                os.remove(cookie_file)


# =====================================================
# SEND MEDIA
# =====================================================

async def send_media(message: Message, files):

    if len(files) == 1:

        path = files[0]

        extension = Path(path).suffix.lower()

        file = FSInputFile(path)

        if extension in (
            ".jpg",
            ".jpeg",
            ".png",
            ".webp"
        ):

            await message.answer_photo(
                photo=file,
                caption="✅ دانلود با موفقیت انجام شد."
            )

        else:

            await message.answer_video(
                video=file,
                caption="✅ دانلود با موفقیت انجام شد.",
                supports_streaming=True
            )

        return

    media = []

    for path in files[:10]:

        extension = Path(path).suffix.lower()

        file = FSInputFile(path)

        if extension in (
            ".jpg",
            ".jpeg",
            ".png",
            ".webp"
        ):

            media.append(
                InputMediaPhoto(media=file)
            )

        else:

            media.append(
                InputMediaVideo(
                    media=file,
                    supports_streaming=True
                )
            )

    if media:

        await message.answer_media_group(
            media=media
        )


# =====================================================
# START
# =====================================================

@dp.message(CommandStart())
async def start_handler(message: Message):

    stats["users"].add(message.from_user.id)

    text = """
<b>🫥 MRNOBODY INSTAGRAM DOWNLOADER</b>

━━━━━━━━━━━━━━━━━━

سلام! خوش اومدی 👋

با این ربات می‌تونی محتوای عمومی و محتوایی که مجاز به دسترسی و دانلودش هستی از اینستاگرام دریافت کنی.

<b>امکانات:</b>

📥 دانلود ویدیو
🎬 دانلود ریلز
🖼 دریافت تصاویر
⚡ پردازش سریع
🔒 رابط کاربری ساده

━━━━━━━━━━━━━━━━━━

<i>Built by Reza Yousefi (MrNobody)</i>
"""

    await message.answer(
        text,
        reply_markup=main_keyboard()
    )


# =====================================================
# HELP
# =====================================================

@dp.message(Command("help"))
async def help_handler(message: Message):

    await message.answer(
        """
<b>📚 راهنمای استفاده</b>

1️⃣ لینک پست یا ریلز اینستاگرام را کپی کن.

2️⃣ لینک را برای ربات بفرست.

3️⃣ منتظر بمان تا پردازش انجام شود.

4️⃣ فایل دانلودشده را دریافت کن.

━━━━━━━━━━━━━━━━━━

<b>فرمت‌های پشتیبانی‌شده:</b>

• پست
• ریلز
• تصاویر
• ویدیو
""",
        reply_markup=back_keyboard()
    )


# =====================================================
# CALLBACKS
# =====================================================

@dp.callback_query(F.data == "home")
async def home_callback(callback: CallbackQuery):

    await callback.message.edit_text(
        "🫥 <b>MRNOBODY DOWNLOADER</b>\n\nبه منوی اصلی خوش برگشتی.",
        reply_markup=main_keyboard()
    )

    await callback.answer()


@dp.callback_query(F.data == "download")
async def download_callback(callback: CallbackQuery):

    await callback.message.answer(
        "📥 لینک اینستاگرام رو ارسال کن."
    )

    await callback.answer()


@dp.callback_query(F.data == "help")
async def help_callback(callback: CallbackQuery):

    await callback.message.answer(
        """
<b>📚 راهنما</b>

لینک پست یا ریلز اینستاگرام را ارسال کن تا پردازش شود.
""",
        reply_markup=back_keyboard()
    )

    await callback.answer()


@dp.callback_query(F.data == "stats")
async def stats_callback(callback: CallbackQuery):

    text = f"""
<b>📊 آمار ربات</b>

👥 کاربران: {len(stats["users"])}

📥 دانلودهای موفق: {stats["downloads"]}

⚙️ نسخه: {BOT_VERSION}
"""

    await callback.message.answer(
        text,
        reply_markup=back_keyboard()
    )

    await callback.answer()


# =====================================================
# DOWNLOAD HANDLER
# =====================================================

@dp.message(F.text)
async def download_handler(message: Message):

    url = message.text.strip()

    if not validate_instagram_url(url):

        await message.answer(
            "❌ لینک معتبر اینستاگرام ارسال کن."
        )

        return

    user_id = message.from_user.id

    if user_id not in user_locks:
        user_locks[user_id] = asyncio.Lock()

    lock = user_locks[user_id]

    if lock.locked():

        await message.answer(
            "⏳ یک دانلود در حال انجام داری. لطفاً صبر کن."
        )

        return

    async with lock:

        status = await message.answer(
            "⏳ در حال بررسی لینک..."
        )

        try:

            async with DOWNLOAD_LIMIT:

                await status.edit_text(
                    "📥 در حال دانلود محتوا...\n\nلطفاً صبر کن."
                )

                with tempfile.TemporaryDirectory() as temp_dir:

                    info, files = await asyncio.to_thread(
                        download_instagram,
                        url,
                        temp_dir
                    )

                    await status.edit_text(
                        "📤 دانلود انجام شد؛ در حال ارسال فایل..."
                    )

                    await send_media(
                        message,
                        files
                    )

                    stats["downloads"] += 1

                    stats["users"].add(user_id)

                    await status.delete()

        except Exception as error:

            logger.error(
                "Download failed | User: %s | Error type: %s",
                user_id,
                type(error).__name__
            )

            await status.edit_text(
                """
❌ <b>دانلود انجام نشد.</b>

ممکن است:

• لینک معتبر نباشد.
• محتوای موردنظر در دسترس نباشد.
• اینستاگرام درخواست را محدود کرده باشد.
• تنظیمات کوکی مشکل داشته باشد.

لطفاً بعداً دوباره امتحان کن.
"""
            )


# =====================================================
# MAIN
# =====================================================

async def main():

    if not BOT_TOKEN:

        raise RuntimeError(
            "BOT_TOKEN is missing."
        )

    logger.info(
        "MrNobody Instagram Downloader is starting..."
    )

    await bot.delete_webhook(
        drop_pending_updates=True
    )

    await dp.start_polling(
        bot
    )


if __name__ == "__main__":

    try:

        asyncio.run(main())

    except KeyboardInterrupt:

        logger.info("Bot stopped.")
