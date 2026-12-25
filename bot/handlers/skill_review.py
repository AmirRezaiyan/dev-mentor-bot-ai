import logging
import math

from django.utils import timezone

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from asgiref.sync import sync_to_async

from bot.services.skill_review_service import (
    answer_skill_review_sync,
    cancel_skill_review_sync,
    start_skill_review_sync,
)
from bot.ui.keyboards import REVIEW_SKILLS_BUTTON, main_menu_keyboard, skill_review_keyboard
from bot.ui.messages import _persian_digits, format_skill_review_question, format_skill_review_result

router = Router()
logger = logging.getLogger(__name__)


async def _remove_review_keyboard(message: Message) -> None:
    try:
        await message.edit_reply_markup(reply_markup=None)
    except Exception:
        logger.debug("Could not remove a skill review keyboard", exc_info=True)


@router.message(Command("review_skills"))
@router.message(F.text == REVIEW_SKILLS_BUTTON)
async def start_skill_review(message: Message):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    try:
        session = await sync_to_async(start_skill_review_sync)(telegram_id)
    except Exception:
        logger.exception("Could not start spaced-repetition review for telegram_id=%s", telegram_id)
        await message.answer("فعلاً جلسهٔ مرور آماده نشد. اطلاعات مرورهای قبلی حفظ شده؛ کمی بعد دوباره تلاش کن.", reply_markup=main_menu_keyboard())
        return
    if session is None:
        await message.answer("پروفایل پیدا نشد. ابتدا /start را بزن.", reply_markup=main_menu_keyboard())
        return
    if session.get("status") == "no_due":
        next_review = session.get("next_review_at")
        if next_review is None:
            text = "هنوز مهارتی برای مرور زمان‌بندی نشده است. ابتدا /assess را اجرا کن یا چند راه‌حل بفرست تا برای مهارت‌ها برنامهٔ مرور ساخته شود."
        else:
            days_remaining = max(1, math.ceil((next_review - timezone.now()).total_seconds() / 86400))
            text = f"مرور سررسیدشده‌ای نداری. مرور بعدی حدود {_persian_digits(days_remaining)} روز دیگر سررسید می‌شود."
        await message.answer(text, reply_markup=main_menu_keyboard())
        return

    question = session["question"]
    heading = "مرور قبلی ادامه پیدا کرد.\n\n" if session.get("status") == "resumed" else "مرورهای سررسیدشده آماده‌اند.\n\n"
    await message.answer(
        heading + format_skill_review_question(question),
        parse_mode="HTML",
        reply_markup=skill_review_keyboard(session["session_key"], question),
    )


@router.callback_query(F.data.startswith("skillreview:"))
async def skill_review_callback(query: CallbackQuery):
    data = getattr(query, "data", "") or ""
    telegram_id = getattr(getattr(query, "from_user", None), "id", None)
    if telegram_id is None or query.message is None:
        await query.answer("اطلاعات کاربر در دسترس نیست.", show_alert=True)
        return
    parts = data.split(":")
    if len(parts) == 3 and parts[1] == "cancel":
        cancelled = await sync_to_async(cancel_skill_review_sync)(telegram_id, parts[2])
        if cancelled:
            await _remove_review_keyboard(query.message)
            await query.answer("مرور پایان یافت.")
            await query.message.answer("مرور مهارت‌ها متوقف شد.", reply_markup=main_menu_keyboard())
        else:
            await query.answer("این جلسهٔ مرور دیگر فعال نیست. برای دیدن مهارت‌های آمادهٔ مرور، /review_skills را بزن.", show_alert=True)
        return
    if len(parts) != 4:
        await query.answer("این گزینه معتبر نیست. یکی از پاسخ‌های نمایش‌داده‌شده را انتخاب کن.", show_alert=True)
        return
    _, session_key, raw_index, selected = parts
    try:
        index = int(raw_index)
    except ValueError:
        await query.answer("شمارهٔ این پرسش معتبر نیست. جلسه را دوباره شروع کن.", show_alert=True)
        return
    try:
        result = await sync_to_async(answer_skill_review_sync)(telegram_id, session_key, index, selected)
    except Exception:
        logger.exception("Could not record spaced-repetition answer for telegram_id=%s", telegram_id)
        await query.answer("پاسخت ثبت نشد. دوباره همان گزینه را انتخاب کن.", show_alert=True)
        return

    status = result.get("status")
    if status in {"stale", "cancelled", "already_completed", "invalid_state", "next", "completed"}:
        await _remove_review_keyboard(query.message)
    if status == "not_found":
        await query.answer("این جلسه معتبر نیست یا به حساب تو تعلق ندارد.", show_alert=True)
        return
    if status == "invalid":
        await query.answer("این گزینه معتبر نیست.", show_alert=True)
        return
    if status == "stale":
        await query.answer("به این پرسش قبلاً پاسخ داده‌ای. پرسش بعدی را ادامه بده.", show_alert=True)
        return
    if status == "cancelled":
        await query.answer("این جلسه لغو شده است. هر زمان خواستی می‌توانی مرور تازه‌ای شروع کنی.", show_alert=True)
        return
    if status == "already_completed":
        await query.answer("این جلسهٔ مرور قبلاً به پایان رسیده است.")
        return
    if status == "invalid_state":
        await query.answer("وضعیت این جلسه مشخص نیست. یک مرور تازه شروع کن.", show_alert=True)
        return

    await query.answer()
    if status == "next":
        question = result["question"]
        await query.message.answer(
            format_skill_review_question(question),
            parse_mode="HTML",
            reply_markup=skill_review_keyboard(session_key, question),
        )
        return
    if status == "completed":
        await query.message.answer(
            format_skill_review_result(result["summary"]),
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
