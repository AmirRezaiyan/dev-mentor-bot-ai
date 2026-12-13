import logging
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from asgiref.sync import sync_to_async
from django.conf import settings

from bot.models import BotUser
from bot.utils.security import is_debug_user_allowed
from bot.services.debug_service import debug_code_prompt
from bot.ui.keyboards import DEBUG_BUTTON
from bot.ui.messages import format_result

router = Router()
logger = logging.getLogger(__name__)
logger.info("bot.handlers.debug module imported")


def _is_debug_allowed(user_id: int | None) -> bool:
    return is_debug_user_allowed(user_id, settings.DEBUG_ALLOWED_IDS)


@router.message(Command("debug"))
@router.message(F.text == DEBUG_BUTTON)
async def debug_command(message: Message):
    user_id = getattr(message.from_user, "id", None)
    if not _is_debug_allowed(user_id):
        await message.answer("⛔ دسترسی به این قابلیت برای حساب شما فعال نیست.")
        return

    logger.info("debug_command called by %s", getattr(message.from_user, "id", None))
    def _get_or_create():
        obj, created = BotUser.objects.get_or_create(telegram_id=message.from_user.id, defaults={"username": getattr(message.from_user, "username", None)})
        return obj

    try:
        user = await sync_to_async(_get_or_create)()
    except Exception:
        logger.exception("Could not load debug settings for user_id=%s", user_id)
        await message.answer("فعلاً نتوانستم وضعیت دستیار دیباگ را بارگذاری کنم. کمی بعد دوباره تلاش کن.")
        return

    text = (message.text or "").strip()
    parts = text.split()
    if len(parts) >= 2:
        arg = parts[1].lower()
        if arg in ("on", "enable", "1"):
            await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user.telegram_id).update(debug_mode=True))()
            await message.answer("🟢 حالت دیباگ فعال شد — حالا هرکدوم از پیام‌های کد شما بررسی خواهد شد.")
            return
        if arg in ("off", "disable", "0"):
            await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user.telegram_id).update(debug_mode=False))()
            await message.answer("🔴 حالت دیباگ غیرفعال شد.")
            return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="On ✅" if user.debug_mode else "On", callback_data="debug:on"),
            InlineKeyboardButton(text="Off ✅" if not user.debug_mode else "Off", callback_data="debug:off"),
        ]
    ])

    status = "فعال" if user.debug_mode else "غیرفعال"
    await message.answer(f"🛠️ حالت دیباگ: {status}\nبرای تغییر، از دکمه‌ها استفاده کنید.", reply_markup=kb)


@router.callback_query(F.data.startswith("debug:"))
async def debug_callback(query: CallbackQuery):
    if not _is_debug_allowed(getattr(query.from_user, "id", None)):
        await query.answer("⛔ دسترسی مجاز نیست.", show_alert=True)
        return

    if query.message is None:
        await query.answer("پیام تنظیمات دیگر در دسترس نیست. /debug را دوباره بزن.", show_alert=True)
        return

    await query.answer()
    logger.info("debug_callback by %s data=%s", getattr(query.from_user, "id", None), query.data)
    data = query.data or ""
    action = data.split(":", 1)[1] if ":" in data else ""
    try:
        user = await sync_to_async(lambda: BotUser.objects.filter(telegram_id=query.from_user.id).first())()
    except Exception:
        logger.exception("Could not load debug user for user_id=%s", query.from_user.id)
        if query.message:
            await query.message.answer("فعلاً نتوانستم تنظیم دیباگ را تغییر بدهم. دوباره تلاش کن.")
        return
    if not user:
        if query.message:
            await query.message.answer("پروفایلی پیدا نشد. ابتدا /start را بزن.")
        return

    if action == "on":
        try:
            await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user.telegram_id).update(debug_mode=True))()
        except Exception:
            logger.exception("Could not enable debug mode for user_id=%s", user.telegram_id)
            if query.message:
                await query.message.answer("فعال‌سازی دیباگ انجام نشد. دوباره تلاش کن.")
            return
        await query.message.edit_text("🟢 حالت دیباگ فعال شد — حالا هرکدوم از پیام‌های کد شما بررسی خواهد شد.")
        return
    if action == "off":
        try:
            await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user.telegram_id).update(debug_mode=False))()
        except Exception:
            logger.exception("Could not disable debug mode for user_id=%s", user.telegram_id)
            if query.message:
                await query.message.answer("غیرفعال‌سازی دیباگ انجام نشد. دوباره تلاش کن.")
            return
        await query.message.edit_text("🔴 حالت دیباگ غیرفعال شد.")
        return

    if query.message:
        await query.message.answer("این گزینه دیگر معتبر نیست. /debug را دوباره بزن.")


def _looks_like_code(text: str) -> bool:
    if not text:
        return False
    t = text.strip()
    if "```" in t:
        return True
    lines = t.splitlines()
    if len(lines) >= 2:
        code_indicators = ["def ", "class ", "import ", "console.log", "println", "#include", "public ", "func "]
        for kw in code_indicators:
            if kw in t:
                return True
        if lines[0].strip().endswith(":"):
            return True
        if any(";" in l for l in lines[:5]) or any(":" in l for l in lines[:5]) or any("(" in l for l in lines[:3]):
            return True
    return False


@router.message(lambda m: bool(m.text) and not m.text.strip().startswith("/"))
async def debug_message_listener(message: Message):
    if not _is_debug_allowed(getattr(message.from_user, "id", None)):
        return UNHANDLED

    logger.info("debug_message_listener called by %s", getattr(message.from_user, "id", None))
    try:
        user = await sync_to_async(lambda: BotUser.objects.filter(telegram_id=message.from_user.id).first())()
    except Exception:
        logger.exception("Could not load debug user for user_id=%s", message.from_user.id)
        await message.answer("فعلاً نتوانستم درخواست را بررسی کنم. کمی بعد دوباره تلاش کن.")
        return
    if not user:
        return UNHANDLED
    if not getattr(user, "debug_mode", False):
        return UNHANDLED

    text = message.text or ""
    if not _looks_like_code(text):
        return UNHANDLED

    progress = None
    try:
        progress = await message.answer("⏳ کد را بررسی می‌کنم…")
    except Exception:
        logger.exception("Could not send debug progress user_id=%s", user.telegram_id)

    try:
        resp = await debug_code_prompt(
            text,
            language_hint=user.primary_language or None,
            telegram_id=user.telegram_id,
        )
        if not resp or resp.startswith("⚠️"):
            raise RuntimeError("debug provider returned no usable result")
        response_text = format_result("🛠 نتیجهٔ بررسی کد", resp)
    except Exception:
        logger.exception("Debug analysis failed for user_id=%s", user.telegram_id)
        response_text = "تحلیل کد فعلاً در دسترس نیست. کمی بعد دوباره کد را بفرست."
    if progress:
        try:
            await progress.edit_text(response_text, parse_mode="HTML")
            return
        except Exception:
            logger.exception("Could not update debug result message user_id=%s", user.telegram_id)
    await message.answer(response_text, parse_mode="HTML")


@router.message(lambda m: bool(m.text) and m.text.strip().startswith("/"))
async def _debug_log_incoming_command(message: Message):
    try:
        command = (message.text or "").split(maxsplit=1)[0].split("@", 1)[0]
        logger.info("incoming command=%s from=%s", command, getattr(message.from_user, "id", None))
    except Exception:
        logger.exception("failed logging incoming command")
    return UNHANDLED
