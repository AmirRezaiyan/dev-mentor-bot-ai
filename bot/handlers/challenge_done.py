import logging
from uuid import uuid4

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from asgiref.sync import sync_to_async
from django.utils import timezone

from bot.models import BotUser, DailyChallenge, ChallengeAttempt
from bot.states import ChallengeSubmission
from bot.utils.security import ALLOWED_SUBMISSION_EXTENSIONS
from bot.ui.keyboards import SUBMIT_SOLUTION_BUTTON, main_menu_keyboard, submission_keyboard
from bot.utils.submission_state import clear_active_submission_state

router = Router()
logger = logging.getLogger(__name__)


async def _begin_submission(message: Message, user_id: int, state: FSMContext):
    try:
        user = await sync_to_async(lambda: BotUser.objects.filter(telegram_id=user_id).first())()
    except Exception:
        logger.exception("Could not load user before submission setup user_id=%s", user_id)
        await message.answer("فعلاً بررسی پروفایلت انجام نشد. کمی بعد دوباره تلاش کن؛ اطلاعاتت حفظ شده است.", reply_markup=main_menu_keyboard())
        return
    if not user:
        await message.answer("برای استفاده از این بخش، ابتدا پروفایلت را با /start کامل کن.", reply_markup=main_menu_keyboard())
        return
    if not (user.primary_language and user.experience_level and user.goal):
        await message.answer("برای ارسال پاسخ تمرین، ابتدا زبان، سطح تجربه و هدفت را در پروفایل ثبت کن؛ /start را بزن.", reply_markup=main_menu_keyboard())
        return

    today = timezone.localdate()
    try:
        dc = await sync_to_async(lambda: DailyChallenge.objects.filter(user=user, date=today).first())()
    except Exception:
        logger.exception("Could not load today's challenge before submission user_id=%s", user_id)
        await message.answer("فعلاً بررسی تمرین امروز انجام نشد. کمی بعد دوباره تلاش کن.", reply_markup=main_menu_keyboard())
        return
    if not dc:
        await message.answer("هنوز تمرین امروز را دریافت نکرده‌ای. ابتدا /daily_challenge را بزن.", reply_markup=main_menu_keyboard())
        return

    try:
        attempt = await sync_to_async(lambda: ChallengeAttempt.objects.filter(user=user, date=today).first())()
    except Exception:
        logger.exception("Could not check today's attempt before submission user_id=%s", user_id)
        await message.answer("فعلاً وضعیت ارسال امروز مشخص نشد. کمی بعد دوباره تلاش کن.", reply_markup=main_menu_keyboard())
        return
    if attempt:
        await message.answer(
            "✅ پاسخ امروزت قبلاً ثبت شده است.\nبرای دیدن نتیجه و سابقه، وارد بخش «پیشرفت من» شو.",
            reply_markup=main_menu_keyboard(),
        )
        return

    try:
        cleanup_result = await clear_active_submission_state(state, user_id)
        if cleanup_result is False:
            await message.answer("یک ارسال قبلی هنوز در حال پردازش است. کمی بعد دوباره تلاش کن یا برای لغو آن /cancel را بزن.")
            return
        await state.clear()
        await state.set_state(ChallengeSubmission.awaiting_submission)
        await state.update_data(
            challenge_key=dc.challenge_key,
            submission_session_id=uuid4().hex,
        )
    except Exception:
        logger.exception("Could not initialize submission state user_id=%s", user_id)
        await message.answer("آماده‌سازی بخش ارسال پاسخ انجام نشد. دوباره /challenge_done را بزن.", reply_markup=main_menu_keyboard())
        return
    await message.answer(
        "<b>ارسال پاسخ تمرین</b>\n\nکدت را در پیام بعدی بفرست یا فایل متنی آن را بارگذاری کن.\n"
        "پسوندهای مجاز: " + ", ".join(sorted(ALLOWED_SUBMISSION_EXTENSIONS)) + ". حداکثر اندازه: ۲۰۰ کیلوبایت.\n"
        "پس از دریافت کد، آن را بررسی می‌کنم و نتیجه و پیشنهادهای بهبود را نشان می‌دهم. برای انصراف، «لغو عملیات» را بزن.",
        parse_mode="HTML",
        reply_markup=submission_keyboard(),
    )


@router.message(Command("challenge_done"))
@router.message(F.text == SUBMIT_SOLUTION_BUTTON)
async def challenge_done_handler(message: Message, state: FSMContext):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    await _begin_submission(message, user_id, state)


@router.callback_query(F.data == "nav:submit")
async def begin_submission_callback(query: CallbackQuery, state: FSMContext):
    await query.answer()
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if user_id is None or query.message is None:
        return
    await _begin_submission(query.message, user_id, state)
