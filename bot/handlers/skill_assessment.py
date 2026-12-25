import logging
from aiogram import F, Router
from aiogram.types import CallbackQuery, Message
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from asgiref.sync import sync_to_async

from bot.models import BotUser
from bot.services.skill_assessment_service import (
    answer_skill_assessment_sync,
    cancel_skill_assessment_sync,
    start_skill_assessment_sync,
)
from bot.services.skill_review_service import cancel_latest_skill_session_sync
from bot.utils.submission_state import clear_active_submission_state
from bot.ui.keyboards import ASSESSMENT_BUTTON, main_menu_keyboard, skill_assessment_keyboard
from bot.ui.messages import format_skill_assessment_question, format_skill_assessment_result

router = Router()
logger = logging.getLogger(__name__)


async def _remove_assessment_keyboard(message: Message) -> None:
    """Disable consumed/stale assessment buttons without interrupting the flow."""
    try:
        await message.edit_reply_markup(reply_markup=None)
    except Exception:
        # The answer is already persisted; a Telegram UI cleanup failure must not
        # make the user lose the next question or the completed result.
        logger.debug("Could not remove a skill assessment keyboard", exc_info=True)


@sync_to_async
def _user_exists(telegram_id: int) -> bool:
    return BotUser.objects.filter(telegram_id=telegram_id).exists()


@router.message(Command("assess"))
@router.message(F.text == ASSESSMENT_BUTTON)
async def start_skill_assessment(message: Message, state: FSMContext):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    try:
        if not await _user_exists(telegram_id):
            await message.answer("برای شروع، ابتدا /start را بزن و پروفایلت را تکمیل کن.", reply_markup=main_menu_keyboard())
            return
        cleanup = await clear_active_submission_state(state, telegram_id)
        if cleanup is False:
            await message.answer("یک ارسال قبلی هنوز در حال پردازش است؛ سنجش مهارت شروع نشد. کمی بعد دوباره تلاش کن.")
            return
        await state.clear()
        session = await sync_to_async(start_skill_assessment_sync)(telegram_id)
    except Exception:
        logger.exception("Could not start skill assessment for telegram_id=%s", telegram_id)
        await message.answer("شروع سنجش مهارت انجام نشد. کمی بعد دوباره تلاش کن؛ پیشرفت قبلی‌ات حفظ شده است.", reply_markup=main_menu_keyboard())
        return
    if session is None:
        await message.answer("پروفایلی برای این حساب پیدا نکردم. ابتدا /start را بزن.")
        return
    question = session["question"]
    await message.answer(
        "<b>🎯 سنجش هوشمند مهارت</b>\n\n"
        "این سنجش شامل ۱۲ پرسش کوتاه در ۶ مهارت است. ترتیب پرسش‌ها با توجه به سابقهٔ تمرینت تنظیم می‌شود و سطح پرسش دوم هر مهارت به پاسخ اولت بستگی دارد. نتیجه فقط یک برآورد آموزشی است و مدرک یا گواهی مهارت محسوب نمی‌شود.\n\n"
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
        if cancelled:
            await _remove_assessment_keyboard(query.message)
            await query.answer("آزمون لغو شد.")
            await query.message.answer("سنجش مهارت متوقف شد. هر زمان خواستی می‌توانی دوباره شروع کنی.", reply_markup=main_menu_keyboard())
        else:
            await query.answer("این جلسهٔ سنجش دیگر فعال نیست. برای شروع دوباره، /assess را بزن.", show_alert=True)
        return
    if len(parts) != 4:
        await query.answer("این گزینه در این پرسش وجود ندارد. یکی از گزینه‌های نمایش‌داده‌شده را انتخاب کن. یکی از پاسخ‌های نمایش‌داده‌شده را انتخاب کن.", show_alert=True)
        return
    _, session_key, raw_index, selected = parts
    try:
        index = int(raw_index)
    except ValueError:
        await query.answer("شمارهٔ این پرسش معتبر نیست. جلسه را دوباره از /assess شروع کن.", show_alert=True)
        return

    try:
        result = await sync_to_async(answer_skill_assessment_sync)(
            telegram_id, session_key, index, selected
        )
    except Exception:
        logger.exception("Could not record skill assessment answer for telegram_id=%s", telegram_id)
        await query.answer("پاسخت ثبت نشد. دوباره همان گزینه را انتخاب کن.", show_alert=True)
        return

    status = result.get("status")
    if status in {"stale", "cancelled", "already_completed", "invalid_state", "next", "completed"}:
        await _remove_assessment_keyboard(query.message)

    if status == "not_found":
        await query.answer("این جلسه معتبر نیست یا به حساب تو تعلق ندارد.", show_alert=True)
        return
    if status == "invalid":
        await query.answer("این این گزینه در این پرسش وجود ندارد. یکی از گزینه‌های نمایش‌داده‌شده را انتخاب کن. یکی از پاسخ‌های نمایش‌داده‌شده را انتخاب کن.", show_alert=True)
        return
    if status == "stale":
        await query.answer("به این پرسش قبلاً پاسخ داده‌ای. پرسش بعدی را ادامه بده.", show_alert=True)
        return
    if status == "cancelled":
        await query.answer("این جلسه لغو شده است. برای شروع دوباره /assess را بزن.", show_alert=True)
        return
    if status == "already_completed":
        # Older inline buttons must never re-send the full completion summary.
        await query.answer("این جلسه قبلاً به پایان رسیده است. نتیجهٔ آن در سابقه‌ات ثبت شده.")
        return
    if status == "invalid_state":
        await query.answer("وضعیت این جلسه مشخص نیست. برای ادامه، یک سنجش تازه با /assess شروع کن.", show_alert=True)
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



@router.message(StateFilter(None), Command("cancel"))
async def cancel_active_assessment_command(message: Message):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    cancelled = await sync_to_async(cancel_latest_skill_session_sync)(telegram_id)
    messages = {
        "assessment": "سنجش مهارت متوقف شد. هر زمان خواستی می‌توانی دوباره شروع کنی.",
        "review": "مرور مهارت‌ها لغو شد.",
    }
    await message.answer(
        messages.get(cancelled, "آزمون یا مرور فعالی برای لغو وجود ندارد."),
        reply_markup=main_menu_keyboard(),
    )
