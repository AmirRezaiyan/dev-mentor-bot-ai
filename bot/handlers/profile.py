import logging

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from asgiref.sync import sync_to_async
from bot.models import BotUser
from bot.states import Onboarding
from bot.ui.keyboards import PROFILE_BUTTON, main_menu_keyboard, onboarding_keyboard, profile_keyboard
from bot.ui.messages import format_onboarding_prompt, format_profile
from bot.utils.submission_state import clear_active_submission_state

router = Router()
logger = logging.getLogger(__name__)

@sync_to_async
def get_user(telegram_id):
    try:
        return BotUser.objects.get(telegram_id=telegram_id)
    except BotUser.DoesNotExist:
        return None

@router.message(Command("profile"))
@router.message(F.text == PROFILE_BUTTON)
async def profile_handler(message: Message):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    try:
        user = await get_user(user_id)
    except Exception:
        logger.exception("Could not load profile for user_id=%s", user_id)
        await message.answer("فعلاً نمایش پروفایل انجام نشد. اطلاعاتت دست‌نخورده است؛ کمی بعد دوباره تلاش کن.", reply_markup=main_menu_keyboard())
        return
    if not user:
        await message.answer("پروفایلی برای این حساب پیدا نکردم. برای ساختنش /start را بزن.", reply_markup=main_menu_keyboard())
        return
    await message.answer(
        format_profile(user),
        parse_mode="HTML",
        reply_markup=profile_keyboard(),
    )


@router.callback_query(F.data == "profile:edit")
async def edit_profile_callback(query: CallbackQuery, state: FSMContext):
    if not query.message or not hasattr(query.message, "answer"):
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    cleanup_result = await clear_active_submission_state(state, query.from_user.id)
    if cleanup_result is False:
        await query.answer("یک ارسال قبلی هنوز در حال پردازش است و نتوانستم آن را با اطمینان متوقف کنم. وضعیت فعلی حفظ شده است.", show_alert=True)
        return
    await query.answer()
    await state.clear()
    await state.set_state(Onboarding.language)
    await query.message.answer(
        "<b>ویرایش پروفایل</b>\n\n" + format_onboarding_prompt("language"),
        parse_mode="HTML",
        reply_markup=onboarding_keyboard("language"),
    )
