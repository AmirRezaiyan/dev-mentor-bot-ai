import logging
from aiogram import Router
from aiogram.types import Message
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from asgiref.sync import sync_to_async
from django.db import IntegrityError, transaction

from bot.states import Onboarding
from bot.models import BotUser
from bot.ui.keyboards import main_menu_keyboard, onboarding_keyboard
from bot.ui.messages import format_onboarding_prompt, format_profile
from bot.utils.submission_state import clear_active_submission_state

logger = logging.getLogger(__name__)
router = Router()


@sync_to_async
def get_or_create_user_safe(from_user):
    """
    Safe get_or_create that handles race conditions.
    Returns (user, created_bool).
    """
    try:
        user = BotUser.objects.get(telegram_id=from_user.id)
        return user, False
    except BotUser.DoesNotExist:
        pass

    try:
        with transaction.atomic():
            user = BotUser.objects.create(
                telegram_id=from_user.id,
                username=getattr(from_user, "username", None),
            )
            return user, True
    except IntegrityError:
        user = BotUser.objects.get(telegram_id=from_user.id)
        return user, False


@router.message(CommandStart())
async def start_handler(message: Message, state: FSMContext):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is not None:
        cleanup_result = await clear_active_submission_state(state, user_id)
        if cleanup_result is False:
            await message.answer("یک ارسال قبلی هنوز در حال پردازش است و نتوانستم آن را با اطمینان متوقف کنم. وضعیت فعلی حفظ شده؛ کمی بعد دوباره تلاش کن.")
            return
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. یک‌بار دیگر /start را بزن.")
        return

    try:
        user, created = await get_or_create_user_safe(message.from_user)
    except Exception:
        logger.exception("Could not load or create profile for user_id=%s", user_id)
        await message.answer("فعلاً بارگذاری پروفایلت انجام نشد. اطلاعاتت حفظ شده؛ چند لحظهٔ دیگر دوباره /start را بزن.")
        return
    logger.info("start called by user_id=%s created=%s", user_id, created)

    missing_step = next(
        (step for step, field in (("language", "primary_language"), ("experience", "experience_level"), ("goal", "goal")) if not getattr(user, field)),
        None,
    )
    if missing_step:
        await state.clear()
        await state.set_state(getattr(Onboarding, missing_step))
        welcome = "👋 به Dev Mentor خوش آمدی!\nاینجا می‌توانی تمرین کنی، بازخورد بگیری و قدم‌به‌قدم مهارت‌هایت را تقویت کنی.\n\n"
        continuation = "پروفایلت هنوز کامل نشده؛ از همان مرحله ادامه می‌دهیم.\n\n" if not created else "برای پیشنهاد تمرین‌های مناسب، ابتدا در سه گام کوتاه پروفایلت را تنظیم کن.\n\n"
        await message.answer(
            welcome + continuation + format_onboarding_prompt(missing_step),
            parse_mode="HTML",
            reply_markup=onboarding_keyboard(missing_step),
        )
        return

    await state.clear()
    await message.answer(
        f"👋 خوش برگشتی!\n\n{format_profile(user)}\n\nبرای شروع، یکی از بخش‌های منوی پایین را انتخاب کن.",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("restart_onboarding"))
async def restart_onboarding(message: Message, state: FSMContext):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is not None:
        cleanup_result = await clear_active_submission_state(state, user_id)
        if cleanup_result is False:
            await message.answer("یک ارسال قبلی هنوز در حال پردازش است و نتوانستم آن را با اطمینان متوقف کنم. وضعیت فعلی حفظ شده؛ کمی بعد دوباره تلاش کن.")
            return
    if user_id is None:
        await message.answer("شناسهٔ کاربری در دسترس نیست. لطفاً دوباره تلاش کن.")
        return
    try:
        user, _ = await get_or_create_user_safe(message.from_user)
    except Exception:
        logger.exception("Could not restart onboarding for user_id=%s", user_id)
        await message.answer("فعلاً شروع تنظیم پروفایل ممکن نشد. اطلاعات قبلی‌ات حفظ شده؛ کمی بعد دوباره تلاش کن.")
        return
    missing_step = next(
        (step for step, field in (("language", "primary_language"), ("experience", "experience_level"), ("goal", "goal")) if not getattr(user, field)),
        None,
    )
    await state.clear()
    if missing_step is None:
        await message.answer(
            "پروفایلت کامل است. برای تغییر اطلاعات، از بخش پروفایل استفاده کن.\n\n" + format_profile(user),
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
        return
    await state.set_state(getattr(Onboarding, missing_step))
    await message.answer(
        "ادامهٔ تنظیم پروفایل\n\n" + format_onboarding_prompt(missing_step),
        parse_mode="HTML",
        reply_markup=onboarding_keyboard(missing_step),
    )
