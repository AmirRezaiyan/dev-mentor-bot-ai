import logging
import os
from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from asgiref.sync import sync_to_async
from bot.handlers.submission import _read_document_text
from bot.models import BotUser
from bot.services.code_review_standalone_service import MAX_CODE_REVIEW_INPUT_CHARS, review_standalone_code
from bot.states import CodeReviewSubmission
from bot.ui.keyboards import CANCEL_BUTTON, CODE_REVIEW_BUTTON, main_menu_keyboard, submission_keyboard
from bot.ui.messages import format_standalone_code_review
from bot.utils.security import ALLOWED_SUBMISSION_EXTENSIONS, is_payload_too_large
from bot.utils.submission_state import clear_active_submission_state

router = Router()
logger = logging.getLogger(__name__)


@sync_to_async
def _get_user(telegram_id: int):
    return BotUser.objects.filter(telegram_id=telegram_id).first()


@router.message(Command("review"))
@router.message(F.text == CODE_REVIEW_BUTTON)
async def start_code_review(message: Message, state: FSMContext):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم.")
        return
    user = await _get_user(telegram_id)
    if user is None:
        await message.answer("برای استفاده از این بخش، ابتدا پروفایلت را با /start کامل کن.", reply_markup=main_menu_keyboard())
        return
    cleanup = await clear_active_submission_state(state, telegram_id)
    if cleanup is False:
        await message.answer("یک ارسال قبلی هنوز در حال پردازش است؛ بررسی کد شروع نشد. کمی بعد دوباره تلاش کن.")
        return
    await state.clear()
    await state.set_state(CodeReviewSubmission.awaiting_code)
    await state.update_data(review_language=user.primary_language or "Unknown", review_experience=user.experience_level or "junior")
    await message.answer(
        "کدی را که می‌خواهی بررسی شود در پیام بعدی بفرست یا فایل متنی آن را بارگذاری کن. کد اجرا نمی‌شود؛ فقط ساختار و محتوایش را بررسی می‌کنم.\n\n"
        "برای انصراف، دکمهٔ «لغو عملیات» یا فرمان /cancel را بزن.",
        reply_markup=submission_keyboard(),
    )


@router.message(StateFilter(CodeReviewSubmission.awaiting_code), Command("cancel"))
@router.message(StateFilter(CodeReviewSubmission.awaiting_code), F.text == CANCEL_BUTTON)
async def cancel_code_review(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("درخواست بررسی کد لغو شد؛ هر زمان خواستی می‌توانی دوباره شروع کنی.", reply_markup=main_menu_keyboard())


@router.message(StateFilter(CodeReviewSubmission.awaiting_code), Command("menu", "help"))
async def leave_code_review_for_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("بررسی کد متوقف شد. از منوی پایین، بخش موردنظرت را انتخاب کن.", reply_markup=main_menu_keyboard())


@router.message(StateFilter(CodeReviewSubmission.awaiting_code), (F.text & ~F.text.startswith("/")) | F.document)
async def handle_code_review_input(message: Message, state: FSMContext):
    if message.document:
        filename = getattr(message.document, "file_name", None) or ""
        extension = os.path.splitext(filename)[1].lower()
        if extension not in ALLOWED_SUBMISSION_EXTENSIONS:
            await message.answer(
                "این نوع فایل پشتیبانی نمی‌شود. فایل کد را با پسوندی مثل .py یا .js بفرست، یا کد را مستقیماً در پیام قرار بده."
            )
            return
        if is_payload_too_large(getattr(message.document, "file_size", None), None):
            await message.answer("حجم فایل بیشتر از حد مجاز است. لطفاً فایلی کوچک‌تر از ۲۰۰ کیلوبایت بفرست.")
            return
        code = await _read_document_text(message)
    else:
        code = message.text or ""
    if not isinstance(code, str) or not code.strip():
        await message.answer("نتوانستم محتوای فایل را بخوانم. کد را مستقیماً در پیام قرار بده یا فایل متنی با کدگذاری UTF-8 بفرست.")
        return
    if len(code) > MAX_CODE_REVIEW_INPUT_CHARS:
        await message.answer("کد از حد مجاز طولانی‌تر است. لطفاً نسخه‌ای کوتاه‌تر از ۲۰۰ هزار نویسه بفرست.")
        return
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await state.clear()
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم.")
        return
    data = await state.get_data()
    language = data.get("review_language") or "Unknown"
    experience = data.get("review_experience") or "junior"
    user = await _get_user(telegram_id)
    if user is None:
        await state.clear()
        await message.answer("پروفایلی برای این حساب پیدا نکردم. برای ساخت یا تکمیل آن /start را بزن.")
        return
    await state.clear()
    try:
        status = await message.answer("⏳ دارم کد را بررسی می‌کنم…")
        report = await review_standalone_code(user.pk, telegram_id, code, language, experience)
        text = format_standalone_code_review(report)
        try:
            await status.edit_text(text, parse_mode="HTML", reply_markup=main_menu_keyboard())
        except Exception:
            logger.exception("Could not edit standalone code review status")
            await message.answer(text, parse_mode="HTML", reply_markup=main_menu_keyboard())
    except ValueError as exc:
        await message.answer(str(exc), reply_markup=main_menu_keyboard())
    except Exception:
        logger.exception("Standalone code review failed for telegram_id=%s", telegram_id)
        await message.answer("بررسی کد کامل نشد. کد و فایل اصلی تغییر نکرده‌اند؛ کمی بعد دوباره تلاش کن.", reply_markup=main_menu_keyboard())


@router.message(StateFilter(CodeReviewSubmission.awaiting_code))
async def unsupported_code_review_input(message: Message):
    await message.answer("کد را در پیام بعدی قرار بده یا فایل متنی آن را ارسال کن. برای انصراف /cancel را بزن.")
