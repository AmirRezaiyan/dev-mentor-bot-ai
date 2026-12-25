import logging
import re
from uuid import uuid4

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from django.conf import settings

from bot.services.github_explain_service import explain_github_repo
from bot.states import GitHubExplanation
from bot.utils.security import UserRateLimiter, parse_github_repo_url
from bot.ui.keyboards import (
    CANCEL_BUTTON,
    GITHUB_BUTTON,
    HELP_BUTTON,
    cancel_keyboard,
    main_menu_keyboard,
    retry_keyboard,
)
from bot.ui.messages import format_result
from bot.utils.submission_state import clear_active_submission_state

logger = logging.getLogger(__name__)
router = Router()


GITHUB_RE = re.compile(r"https?://github\.com/[^\s]+/[^\s]+", re.I)
_explain_limiter = UserRateLimiter(settings.GITHUB_EXPLAIN_COOLDOWN_SECONDS)


def _allow_explain_request(user_id: int | None) -> bool:
    return user_id is not None and _explain_limiter.allow(user_id)


def _extract_repo_url(text: str) -> str | None:
    text = (text or "").strip()
    if text.startswith("/"):
        parts = text.split(None, 1)
        text = parts[1] if len(parts) > 1 else ""
    match = GITHUB_RE.search(text)
    if not match:
        return None
    url = match.group(0).rstrip(".,;:!?)\"]}")
    return url if _parse_github_repo(url) else None


def _parse_github_repo(url: str) -> tuple[str, str] | None:
    return parse_github_repo_url(url)


async def _finish_explanation(message: Message, status, text: str, markup=None, *, html_message: bool = False):
    kwargs = {"reply_markup": markup}
    if html_message:
        kwargs["parse_mode"] = "HTML"
    if status:
        try:
            return await status.edit_text(text, **kwargs)
        except Exception:
            logger.exception("Could not update GitHub explanation status")
    return await message.answer(text, **kwargs)


async def _github_request_is_current(state: FSMContext | None, request_id: str) -> bool:
    if state is None or await state.get_state() != GitHubExplanation.awaiting_url.state:
        return False
    data = await state.get_data()
    return data.get("github_request_id") == request_id


async def _clear_github_request_if_current(state: FSMContext | None, request_id: str) -> bool:
    if not await _github_request_is_current(state, request_id):
        return False
    await state.clear()
    return True


async def _store_github_retry_message(state: FSMContext | None, request_id: str, response_message) -> None:
    message_id = getattr(response_message, "message_id", None)
    if message_id is None or not await _github_request_is_current(state, request_id):
        return
    await state.update_data(retry_message_id=message_id)


async def _explain_repository(message: Message, user_id: int, repo_url: str, state: FSMContext | None = None):
    if not _allow_explain_request(user_id):
        await message.answer("درخواست‌های تحلیل محدودیت زمانی دارند. کمی صبر کن و بعد دوباره امتحان کن.", reply_markup=main_menu_keyboard())
        return
    request_id = uuid4().hex
    state_ready = state is None
    if state:
        try:
            await state.clear()
            await state.set_state(GitHubExplanation.awaiting_url)
            await state.update_data(
                repo_url=repo_url,
                github_request_id=request_id,
                retry_message_id=None,
            )
            state_ready = True
        except Exception:
            logger.exception("Could not save GitHub retry context user_id=%s", user_id)
    try:
        status = await message.answer("⏳ دارم ساختار مخزن عمومی را بررسی می‌کنم…")
    except Exception:
        logger.exception("Could not send GitHub progress user_id=%s", user_id)
        status = None
    await _store_github_retry_message(state, request_id, status)
    try:
        result = await explain_github_repo(repo_url, telegram_id=user_id)
        if not isinstance(result, str) or not result.strip() or result.startswith("مخزن عمومی در دسترس نیست"):
            raise RuntimeError("repository analysis returned no usable result")
        await _clear_github_request_if_current(state, request_id)
        await _finish_explanation(
            message,
            status,
            format_result("🔎 توضیح مخزن", result),
            html_message=True,
        )
    except Exception:
        logger.exception("Could not explain repository for user_id=%s", user_id)
        response = await _finish_explanation(
            message,
            status,
            "تحلیل مخزن کامل نشد. مطمئن شو مخزن عمومی و در دسترس است؛ بعد دوباره تلاش کن.",
            retry_keyboard("github:retry") if state_ready and state is not None else main_menu_keyboard(),
        )
        await _store_github_retry_message(state, request_id, response)


@router.message(Command("explain_github"))
@router.message(F.text == GITHUB_BUTTON)
async def explain_github_command(message: Message, state: FSMContext | None = None):
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    cleanup_result = await clear_active_submission_state(state, user_id)
    if cleanup_result is False:
        await message.answer("نتوانستم رزرو ارسال قبلی را آزاد کنم؛ وضعیت فعلی حفظ شد. کمی بعد دوباره تلاش کن.")
        return
    repo_url = _extract_repo_url(message.text or "")
    if not repo_url:
        if state:
            await state.clear()
            await state.set_state(GitHubExplanation.awaiting_url)
        has_url = bool(re.search(r"https?://", message.text or "", re.IGNORECASE))
        prompt = (
            "این لینک معتبر نیست یا به مخزن عمومی GitHub اشاره نمی‌کند. "
            "لینک را به شکل https://github.com/owner/repository بفرست."
            if has_url
            else "لینک مخزن عمومی GitHub را بفرست. نمونه: https://github.com/owner/repository"
        )
        await message.answer(
            prompt + "\nبرای انصراف، «لغو عملیات» را بزن.",
            reply_markup=cancel_keyboard("لینک مخزن را بفرست"),
        )
        return
    await _explain_repository(message, user_id, repo_url, state)


@router.message(StateFilter(GitHubExplanation.awaiting_url), Command("cancel"))
@router.message(StateFilter(GitHubExplanation.awaiting_url), Command("menu", "help"))
@router.message(StateFilter(GitHubExplanation.awaiting_url), F.text == CANCEL_BUTTON)
@router.message(StateFilter(GitHubExplanation.awaiting_url), F.text == HELP_BUTTON)
async def cancel_github_explanation(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("درخواست تحلیل مخزن لغو شد. هر زمان خواستی می‌توانی دوباره شروع کنی.", reply_markup=main_menu_keyboard())


@router.callback_query(StateFilter(GitHubExplanation.awaiting_url), F.data == "nav:menu")
async def leave_github_for_menu_callback(query: CallbackQuery, state: FSMContext):
    await query.answer()
    await state.clear()
    if query.message:
        await query.message.answer(
            "به منوی اصلی برگشتی.\n\nاز گزینه‌های پایین، بخشی را که نیاز داری انتخاب کن.",
            reply_markup=main_menu_keyboard(),
        )


@router.message(StateFilter(GitHubExplanation.awaiting_url), F.text & ~F.text.startswith("/"))
async def receive_github_url(message: Message, state: FSMContext):
    if (message.text or "").strip() == GITHUB_BUTTON:
        await message.answer("لینک عمومی GitHub را بفرست. برای انصراف، «لغو عملیات» را انتخاب کن.")
        return
    repo_url = _extract_repo_url(message.text or "")
    if not repo_url:
        await message.answer("این لینک را به‌عنوان یک مخزن عمومی معتبر GitHub تشخیص ندادم. لینک را به این شکل بفرست: https://github.com/owner/repository")
        return
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    await _explain_repository(message, user_id, repo_url, state)


@router.message(StateFilter(GitHubExplanation.awaiting_url), ~F.text)
async def reject_non_text_github_input(message: Message):
    await message.answer("لینک GitHub را به‌صورت متن بفرست؛ ارسال تصویر یا فایل به‌جای لینک پشتیبانی نمی‌شود. برای انصراف، «لغو عملیات» را بزن.", reply_markup=cancel_keyboard())


@router.message(lambda m: bool(m.text) and GITHUB_RE.search(m.text))
async def catch_github_url(message: Message, state: FSMContext | None = None):
    repo_url = _extract_repo_url(message.text or "")
    if not repo_url:
        return
    user_id = getattr(getattr(message, "from_user", None), "id", None)
    if user_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    cleanup_result = await clear_active_submission_state(state, user_id)
    if cleanup_result is False:
        await message.answer("نتوانستم رزرو ارسال قبلی را آزاد کنم؛ وضعیت فعلی حفظ شد. کمی بعد دوباره تلاش کن.")
        return
    await _explain_repository(message, user_id, repo_url, state)


@router.callback_query(F.data == "github:retry")
async def retry_github_explanation(query: CallbackQuery, state: FSMContext):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    if await state.get_state() != GitHubExplanation.awaiting_url.state:
        await query.answer("این درخواست دیگر فعال نیست و تغییری ایجاد نشد. لینک مخزن را دوباره بفرست.", show_alert=True)
        return
    data = await state.get_data()
    request_id = data.get("github_request_id")
    expected_message_id = data.get("retry_message_id")
    if (
        not request_id
        or (
            expected_message_id is not None
            and getattr(query.message, "message_id", None) != expected_message_id
        )
    ):
        await query.answer("این دکمه مربوط به درخواست قبلی است. برای تحلیل دوباره، لینک مخزن را مجدداً بفرست.", show_alert=True)
        return
    await query.answer("دارم دوباره تلاش می‌کنم…")
    repo_url = data.get("repo_url")
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if not repo_url or user_id is None or query.message is None:
        if query.message:
            await query.message.answer("لینک درخواست قبلی در دسترس نیست. لینک مخزن را دوباره بفرست.", reply_markup=main_menu_keyboard())
        return
    await _explain_repository(query.message, user_id, repo_url, state)
