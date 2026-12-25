import logging
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from asgiref.sync import sync_to_async

from bot.models import BotUser
from bot.services.challenge_service import get_last_attempts, compute_streak_for_user
from bot.ui.keyboards import PROGRESS_BUTTON, main_menu_keyboard
from bot.ui.messages import format_attempts

logger = logging.getLogger(__name__)
router = Router()


async def _show_progress(message: Message, user_id: int):
    try:
        status = await message.answer("⏳ دارم سابقهٔ تمرین‌هایت را آماده می‌کنم…")
    except Exception:
        logger.exception("Could not send progress status user_id=%s", user_id)
        status = None
    try:
        user = await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user_id).first())()
        if not user:
            text = "برای ثبت و نمایش پیشرفت، ابتدا پروفایلت را با /start کامل کن."
            markup = main_menu_keyboard()
        else:
            attempts = await get_last_attempts(user.telegram_id, limit=10)
            streak = await compute_streak_for_user(user.telegram_id) or 0
            text = format_attempts(attempts or [], streak)
            markup = main_menu_keyboard()
        if status:
            try:
                await status.edit_text(text, parse_mode="HTML")
                return
            except Exception:
                logger.exception("Could not update progress status user_id=%s", user_id)
        await message.answer(text, parse_mode="HTML", reply_markup=markup)
    except Exception:
        logger.exception("Could not load progress for user_id=%s", user_id)
        text = "فعلاً نمایش سابقهٔ تمرین‌ها ممکن نیست. کمی بعد دوباره تلاش کن؛ اطلاعاتت حفظ شده است."
        if status:
            try:
                await status.edit_text(text)
                return
            except Exception:
                logger.exception("Could not update progress failure status user_id=%s", user_id)
        await message.answer(text, reply_markup=main_menu_keyboard())


@router.message(Command("my_attempts"))
@router.message(F.text == PROGRESS_BUTTON)
async def my_attempts_handler(message: Message):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    await _show_progress(message, user_id)


@router.callback_query(F.data == "nav:progress")
async def progress_callback(query: CallbackQuery):
    await query.answer()
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if user_id is None or query.message is None:
        return
    await _show_progress(query.message, user_id)
