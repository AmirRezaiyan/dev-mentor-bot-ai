import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message
from asgiref.sync import sync_to_async

from bot.services.learning_analytics_service import get_learning_analytics_sync
from bot.ui.keyboards import ANALYTICS_BUTTON, main_menu_keyboard
from bot.ui.messages import format_learning_analytics

router = Router()
logger = logging.getLogger(__name__)


@router.message(Command("analytics"))
@router.message(F.text == ANALYTICS_BUTTON)
async def learning_analytics_handler(message: Message):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer(
            "به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.",
            reply_markup=main_menu_keyboard(),
        )
        return

    try:
        report = await sync_to_async(get_learning_analytics_sync)(telegram_id)
        await message.answer(
            format_learning_analytics(report),
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
    except Exception:
        logger.exception("Could not build learning analytics for telegram_id=%s", telegram_id)
        await message.answer(
            "فعلاً گزارش تحلیلی آماده نشد. اطلاعات یادگیری‌ات تغییری نکرده است؛ کمی بعد دوباره تلاش کن.",
            reply_markup=main_menu_keyboard(),
        )
