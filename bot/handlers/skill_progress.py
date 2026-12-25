import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message
from asgiref.sync import sync_to_async

from bot.models import BotUser
from bot.services.skill_progress_service import get_skill_progress_sync
from bot.ui.keyboards import SKILLS_BUTTON, main_menu_keyboard
from bot.ui.messages import format_skill_progress

router = Router()
logger = logging.getLogger(__name__)


async def _show_skill_progress(message: Message, telegram_id: int):
    try:
        user = await sync_to_async(
            lambda: BotUser.objects.filter(telegram_id=telegram_id).first()
        )()
        if user is None:
            await message.answer(
                "برای دیدن وضعیت مهارت‌ها، ابتدا پروفایلت را با /start کامل کن.",
                reply_markup=main_menu_keyboard(),
            )
            return
        progress = await sync_to_async(get_skill_progress_sync)(user.pk, limit=20)
        await message.answer(
            format_skill_progress(progress),
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
    except Exception:
        logger.exception("Could not load skill progress for telegram user_id=%s", telegram_id)
        await message.answer(
            "فعلاً نمایش وضعیت مهارت‌ها ممکن نیست. کمی بعد دوباره تلاش کن؛ اطلاعات قبلی‌ات حفظ شده است.",
            reply_markup=main_menu_keyboard(),
        )


@router.message(Command("skills"))
@router.message(F.text == SKILLS_BUTTON)
async def skill_progress_handler(message: Message):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    await _show_skill_progress(message, telegram_id)
