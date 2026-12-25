import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from asgiref.sync import sync_to_async
from django.utils import timezone

from bot.models import BotUser, DailyChallenge
from bot.services.challenge_service import DailyChallengeUnavailable, generate_and_get_daily_challenge
from bot.services.challenge_hint_service import get_progressive_hint
from bot.ui.keyboards import (
    DAILY_CHALLENGE_BUTTON,
    main_menu_keyboard,
    retry_keyboard,
    challenge_keyboard,
    hint_stage_keyboard,
)
from bot.ui.messages import format_challenge, format_result

router = Router()
logger = logging.getLogger(__name__)


async def _finish_request(message: Message, status_message, text: str, reply_markup=None, *, html_message: bool = False):
    kwargs = {"reply_markup": reply_markup}
    if html_message:
        kwargs["parse_mode"] = "HTML"
    if status_message:
        try:
            edit_kwargs = dict(kwargs)
            if not isinstance(reply_markup, InlineKeyboardMarkup):
                edit_kwargs.pop("reply_markup", None)
            await status_message.edit_text(text, **edit_kwargs)
            return
        except Exception:
            logger.exception("Could not update daily challenge status message")
    await message.answer(text, **kwargs)


async def _present_daily_challenge(message: Message, user_id: int):
    try:
        status_message = await message.answer("⏳ دارم تمرین امروز را بر اساس پروفایلت آماده می‌کنم…")
    except Exception:
        logger.exception("Could not send daily challenge progress for user_id=%s", user_id)
        status_message = None

    try:
        user = await sync_to_async(
            lambda: BotUser.objects.filter(telegram_id=user_id).first()
        )()
        if not user:
            await _finish_request(
                message,
                status_message,
                "برای استفاده از این بخش، ابتدا پروفایلت را با /start کامل کن.",
                main_menu_keyboard(),
            )
            return
        if not (user.primary_language and user.experience_level and user.goal):
            await _finish_request(
                message,
                status_message,
                "برای دریافت تمرین متناسب با سطح و هدفت، ابتدا پروفایلت را با /start کامل کن.",
                main_menu_keyboard(),
            )
            return

        challenge = await generate_and_get_daily_challenge(user)
        if not challenge:
            raise DailyChallengeUnavailable
        await _finish_request(
            message,
            status_message,
            format_challenge(challenge, user),
            challenge_keyboard(),
            html_message=True,
        )
    except DailyChallengeUnavailable:
        await _finish_request(
            message,
            status_message,
            "فعلاً تمرین امروز آماده نشد. می‌توانی دوباره تلاش کنی؛ اگر مشکل ادامه داشت، کمی بعد برگرد.",
            retry_keyboard("challenge:retry"),
        )
    except Exception:
        logger.exception("Unexpected daily challenge failure for user_id=%s", user_id)
        await _finish_request(
            message,
            status_message,
            "در آماده‌سازی تمرین مشکلی پیش آمد. اطلاعاتت تغییر نکرده؛ دوباره تلاش کن.",
            retry_keyboard("challenge:retry"),
        )


@router.message(Command("daily_challenge"))
@router.message(F.text == DAILY_CHALLENGE_BUTTON)
async def daily_challenge_handler(message: Message):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    await _present_daily_challenge(message, user_id)


@router.callback_query(F.data == "challenge:retry")
async def retry_daily_challenge(query: CallbackQuery):
    await query.answer("دارم دوباره تلاش می‌کنم…")
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if user_id is None or query.message is None:
        return
    await _present_daily_challenge(query.message, user_id)


@router.callback_query((F.data == "challenge:hint") | F.data.startswith("challenge:hint:"))
async def daily_challenge_hint(query: CallbackQuery):
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if user_id is None or query.message is None:
        await query.answer("به اطلاعات حساب تلگرامت دسترسی ندارم.", show_alert=True)
        return
    raw_data = getattr(query, "data", "challenge:hint:1") or "challenge:hint:1"
    try:
        level = 1 if raw_data == "challenge:hint" else int(raw_data.rsplit(":", 1)[1])
    except (TypeError, ValueError):
        level = 0
    await query.answer()
    result = await get_progressive_hint(user_id, level)
    if result.get("error"):
        await query.message.answer(result["error"])
        return
    await query.message.answer(
        format_result(f"💡 راهنمایی {level} از ۳", result["hint"]),
        parse_mode="HTML",
        reply_markup=hint_stage_keyboard(level),
    )
