from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.filters import Command
from asgiref.sync import sync_to_async
from bot.services.advice_service import generate_user_advice
from bot.models import BotUser
from bot.ui.keyboards import ADVICE_BUTTON, main_menu_keyboard, retry_keyboard
from bot.ui.messages import format_result
import logging

router = Router()
logger = logging.getLogger(__name__)

async def _finish_advice(message: Message, status, text: str, markup=None, *, html_message: bool = False):
    kwargs = {"reply_markup": markup} if markup is not None else {}
    if html_message:
        kwargs["parse_mode"] = "HTML"
    if status:
        try:
            edit_kwargs = dict(kwargs)
            if not isinstance(markup, InlineKeyboardMarkup):
                edit_kwargs.pop("reply_markup", None)
            await status.edit_text(text, **edit_kwargs)
            return
        except Exception:
            logger.exception("Could not update advice status message")
    await message.answer(text, **kwargs)


async def _generate_advice(message: Message, user_id: int):
    try:
        status = await message.answer("⏳ دارم پیشنهادهایی متناسب با هدفت آماده می‌کنم…")
    except Exception:
        logger.exception("Could not send advice progress user_id=%s", user_id)
        status = None
    try:
        user = await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user_id).first())()
    except Exception:
        logger.exception("Could not load advice profile user_id=%s", user_id)
        await _finish_advice(message, status, "فعلاً بررسی پروفایلت انجام نشد. کمی بعد دوباره تلاش کن.", main_menu_keyboard())
        return
    if not user:
        await _finish_advice(message, status, "برای دریافت پیشنهادهای متناسب با شرایطت، ابتدا پروفایلت را با /start کامل کن.", main_menu_keyboard())
        return

    if not (user.primary_language and user.experience_level and user.goal):
        await _finish_advice(message, status, "برای آماده شدن پیشنهادهای دقیق‌تر، اطلاعات پروفایلت را با /start کامل کن.", main_menu_keyboard())
        return

    try:
        advice_text = await generate_user_advice(user)
        limited = isinstance(advice_text, str) and "محدودیت درخواست‌های هوش مصنوعی" in advice_text
        if not isinstance(advice_text, str) or not advice_text.strip() or (advice_text.startswith("⚠️") and not limited) or advice_text.startswith("متأسفانه در حال حاضر"):
            raise RuntimeError("advice provider returned no usable text")
        await _finish_advice(
            message,
            status,
            format_result("🧠 راهنمای برنامه‌نویسی", advice_text),
            html_message=True,
        )
    except Exception:
        logger.exception("Could not generate advice for user_id=%s", user_id)
        await _finish_advice(
            message,
            status,
            "فعلاً پیشنهاد مناسبی آماده نشد. دوباره تلاش کن؛ اگر مشکل ادامه داشت، کمی بعد برگرد.",
            retry_keyboard("advice:retry"),
        )


@router.message(Command("advice"))
@router.message(F.text == ADVICE_BUTTON)
async def advice_handler(message: Message):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    await _generate_advice(message, user_id)


@router.callback_query(F.data == "advice:retry")
async def retry_advice_callback(query: CallbackQuery):
    await query.answer("دارم دوباره تلاش می‌کنم…")
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if user_id is None or query.message is None:
        return
    await _generate_advice(query.message, user_id)
