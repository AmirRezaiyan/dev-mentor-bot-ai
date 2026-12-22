import logging
from aiogram import F, Router
from aiogram.types import CallbackQuery, Message
from aiogram.filters import Command
from asgiref.sync import sync_to_async

from bot.models import BotUser
from bot.services.skill_assessment_service import (
    answer_skill_assessment_sync,
    cancel_skill_assessment_sync,
    start_skill_assessment_sync,
)
from bot.ui.keyboards import ASSESSMENT_BUTTON, main_menu_keyboard, skill_assessment_keyboard
from bot.ui.messages import format_skill_assessment_question, format_skill_assessment_result

router = Router()
logger = logging.getLogger(__name__)


@sync_to_async
def _user_exists(telegram_id: int) -> bool:
    return BotUser.objects.filter(telegram_id=telegram_id).exists()


@router.message(Command("assess"))
@router.message(F.text == ASSESSMENT_BUTTON)
async def start_skill_assessment(message: Message):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("شناسهٔ کاربری در دسترس نیست.")
        return
    if not await _user_exists(telegram_id):
        await message.answer("برای شروع، ابتدا /start را بزن و پروفایلت را تکمیل کن.", reply_markup=main_menu_keyboard())
        return
    try:
        session = await sync_to_async(start_skill_assessment_sync)(telegram_id)
    except Exception:
        logger.exception("Could not start skill assessment for telegram_id=%s", telegram_id)
        await message.answer("فعلاً نتوانستم آزمون را شروع کنم. کمی بعد دوباره تلاش کن.", reply_markup=main_menu_keyboard())
        return
    if session is None:
        await message.answer("پروفایل پیدا نشد. ابتدا /start را بزن.")
        return
    question = session["question"]
    await message.answer(
        "<b>🎯 سنجش اولیهٔ مهارت</b>\n\n"
        "۶ پرسش کوتاه داریم. نتیجه یک تخمین اولیه برای تنظیم تمرین‌هاست، نه گواهی مهارت.\n\n"
        + format_skill_assessment_question(question),
        parse_mode="HTML",
        reply_markup=skill_assessment_keyboard(session["session_key"], question),
    )


@router.callback_query(F.data.startswith("assess:"))
async def skill_assessment_callback(query: CallbackQuery):
    data = getattr(query, "data", "") or ""
    telegram_id = getattr(getattr(query, "from_user", None), "id", None)
    if telegram_id is None or query.message is None:
        await query.answer("اطلاعات کاربر در دسترس نیست.", show_alert=True)
        return
    parts = data.split(":")
    if len(parts) == 3 and parts[1] == "cancel":
        cancelled = await sync_to_async(cancel_skill_assessment_sync)(telegram_id, parts[2])
        await query.answer("آزمون لغو شد." if cancelled else "این آزمون دیگر فعال نیست.")
        await query.message.answer("سنجش مهارت لغو شد.", reply_markup=main_menu_keyboard())
        return
    if len(parts) != 4:
        await query.answer("گزینه معتبر نیست.", show_alert=True)
        return
    _, session_key, raw_index, selected = parts
    try:
        index = int(raw_index)
    except ValueError:
        await query.answer("شمارهٔ پرسش معتبر نیست.", show_alert=True)
        return

    try:
        result = await sync_to_async(answer_skill_assessment_sync)(
            telegram_id, session_key, index, selected
        )
    except Exception:
        logger.exception("Could not record skill assessment answer for telegram_id=%s", telegram_id)
        await query.answer("ثبت پاسخ انجام نشد. دوباره تلاش کن.", show_alert=True)
        return

    status = result.get("status")
    if status == "not_found":
        await query.answer("این آزمون معتبر نیست یا متعلق به حساب دیگری است.", show_alert=True)
        return
    if status == "invalid":
        await query.answer("این گزینه معتبر نیست.", show_alert=True)
        return
    if status == "stale":
        await query.answer("این پرسش قبلاً پاسخ داده شده است.", show_alert=True)
        question = result.get("question")
        if question:
            await query.message.answer(
                format_skill_assessment_question(question),
                parse_mode="HTML",
                reply_markup=skill_assessment_keyboard(session_key, question),
            )
        return
    if status == "cancelled":
        await query.answer("این آزمون لغو شده است.", show_alert=True)
        return
    if status == "completed":
        await query.answer("این آزمون قبلاً تکمیل شده است.")
        if result.get("summary"):
            await query.message.answer(
                format_skill_assessment_result(result["summary"]),
                parse_mode="HTML",
                reply_markup=main_menu_keyboard(),
            )
        return
    await query.answer()
    if status == "next":
        question = result["question"]
        await query.message.answer(
            format_skill_assessment_question(question),
            parse_mode="HTML",
            reply_markup=skill_assessment_keyboard(session_key, question),
        )
        return
    if status == "completed":
        await query.message.answer(
            format_skill_assessment_result(result["summary"]),
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
