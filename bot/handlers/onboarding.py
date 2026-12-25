import logging

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from asgiref.sync import sync_to_async

from bot.states import Onboarding
from bot.models import BotUser
from bot.onboarding_data import (
    GOAL_OPTIONS,
    INCOME_CLARIFICATIONS,
    is_broad_goal,
    normalize_programming_language,
)
from bot.ui.keyboards import (
    BACK_BUTTON,
    CANCEL_BUTTON,
    CUSTOM_GOAL_BUTTON,
    language_confirmation_keyboard,
    MENU_BUTTONS,
    OTHER_LANGUAGE_BUTTON,
    experience_keyboard,
    goal_clarification_keyboard,
    goal_retry_keyboard,
    main_menu_keyboard,
    onboarding_keyboard,
)
from bot.ui.messages import format_language_confirmation, format_onboarding_prompt, format_profile

router = Router()
logger = logging.getLogger(__name__)

@sync_to_async
def update_user_field(telegram_id: int, field: str, value: str) -> BotUser:
    user = BotUser.objects.get(telegram_id=telegram_id)
    setattr(user, field, value)
    user.save(update_fields=(field, "updated_at"))
    return user

ONBOARDING_STATES = (Onboarding.language, Onboarding.experience, Onboarding.goal)
ONBOARDING_ALL_STATES = (*ONBOARDING_STATES, Onboarding.language_custom, Onboarding.language_confirm)
EXPERIENCE_LEVELS = {value for value, _ in BotUser.EXPERIENCE_CHOICES}
EXPERIENCE_ALIASES = {
    "jr": "junior", "jun": "junior", "beginner": "junior", "تازه کار": "junior", "تازه‌کار": "junior", "مبتدی": "junior", "🟢 تازه کار": "junior",
    "middle": "mid", "intermediate": "mid", "متوسط": "mid", "🟡 متوسط": "mid",
    "sen": "senior", "advanced": "senior", "پیشرفته": "senior", "ارشد": "senior", "🔵 پیشرفته": "senior",
}
GOAL_CHOICES = dict(GOAL_OPTIONS)
CLARIFICATION_CHOICES = dict(INCOME_CLARIFICATIONS)


async def _save_step(message: Message, state: FSMContext, field: str, value: str, next_state, next_step: str):
    try:
        await update_user_field(message.from_user.id, field, value)
    except Exception:
        logger.exception("Could not save onboarding field=%s user_id=%s", field, message.from_user.id)
        current_state = await state.get_state()
        retry_step = {
            Onboarding.language.state: "language",
            Onboarding.language_custom.state: "language_custom",
            Onboarding.experience.state: "experience",
        }.get(current_state, {"primary_language": "language", "experience_level": "experience"}.get(field, "goal"))
        await message.answer(
            "<b>ذخیرهٔ اطلاعات انجام نشد.</b> چیزی از اطلاعات قبلی حذف نشده؛ همان پاسخ را دوباره بفرست تا دوباره تلاش کنم.",
            parse_mode="HTML",
            reply_markup=_keyboard_for_step(retry_step),
        )
        return False
    await state.set_state(next_state)
    await _send_step(message, next_step)
    return True


def _keyboard_for_step(step: str, *, clarification: bool = False):
    if step == "experience":
        return experience_keyboard()
    if step == "language_confirm":
        return language_confirmation_keyboard()
    if step == "goal" and clarification:
        return goal_clarification_keyboard()
    return onboarding_keyboard(step)


async def _send_step(message: Message, step: str, *, custom: bool = False, clarification: bool | str = False):
    await message.answer(
        format_onboarding_prompt(step, custom=custom, clarification=clarification),
        parse_mode="HTML",
        reply_markup=_keyboard_for_step(step, clarification=clarification),
    )


async def _remember_language_confirmation_message(state: FSMContext, response_message):
    message_id = getattr(response_message, "message_id", None)
    if message_id is not None:
        await state.update_data(language_confirmation_message_id=message_id)


def _normalize_choice(value: str) -> str:
    return " ".join(value.replace("‌", " ").casefold().split())


def _experience_value(value: str) -> str | None:
    normalized = _normalize_choice(value)
    aliases = {**EXPERIENCE_ALIASES, "junior": "junior", "mid": "mid", "senior": "senior"}
    result = aliases.get(normalized, normalized)
    return result if result in EXPERIENCE_LEVELS else None


def _clarified_goal(original: str, focus: str) -> str:
    broad_kind = is_broad_goal(original)
    if broad_kind == "income":
        return f"درآمد از برنامه‌نویسی از طریق {focus}"
    return f"{original} با تمرکز بر {focus}"


@router.message(StateFilter(*ONBOARDING_ALL_STATES), Command("cancel"))
@router.message(StateFilter(*ONBOARDING_ALL_STATES), F.text == CANCEL_BUTTON)
async def cancel_onboarding(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "تنظیم پروفایل متوقف شد و اطلاعات ذخیره‌شده باقی ماند. هر زمان خواستی، با /start ادامه بده.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(StateFilter(*ONBOARDING_ALL_STATES), Command("menu", "help"))
async def leave_onboarding_for_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "تنظیم پروفایل متوقف شد؛ اطلاعات ذخیره‌شده باقی ماند. برای ادامه، هر زمان آماده بودی /start را بزن.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(StateFilter(Onboarding.experience), F.text == BACK_BUTTON)
async def back_to_language(message: Message, state: FSMContext):
    await state.set_state(Onboarding.language)
    await _send_step(message, "language")


@router.message(StateFilter(Onboarding.goal), F.text == BACK_BUTTON)
async def back_to_experience(message: Message, state: FSMContext):
    await state.set_data({})
    await state.set_state(Onboarding.experience)
    await _send_step(message, "experience")


@router.message(StateFilter(Onboarding.language_custom), F.text == BACK_BUTTON)
async def back_to_language_choices(message: Message, state: FSMContext):
    await state.set_state(Onboarding.language)
    await _send_step(message, "language")


@router.message(StateFilter(*ONBOARDING_ALL_STATES), F.text.in_(MENU_BUTTONS))
async def keep_onboarding_step(message: Message, state: FSMContext):
    current = await state.get_state()
    step = "language_confirm" if current == Onboarding.language_confirm.state else "language" if current in {Onboarding.language.state, Onboarding.language_custom.state} else "experience" if current == Onboarding.experience.state else "goal"
    data = await state.get_data()
    clarification = data.get("goal_clarification_kind") if step == "goal" else False
    response_message = await message.answer(
        "برای ادامهٔ تنظیم پروفایل، ابتدا به همین پرسش پاسخ بده یا «لغو عملیات» را انتخاب کن.",
        parse_mode="HTML",
        reply_markup=_keyboard_for_step(step, clarification=clarification),
    )
    if step == "language_confirm":
        await _remember_language_confirmation_message(state, response_message)


@router.message(StateFilter(Onboarding.language), F.text == OTHER_LANGUAGE_BUTTON)
async def request_custom_language(message: Message, state: FSMContext):
    await state.update_data(language_candidate=None, language_confirmation_message_id=None)
    await state.set_state(Onboarding.language_custom)
    await _send_step(message, "language_custom", custom=True)


@router.message(StateFilter(Onboarding.language), F.text & ~F.text.startswith("/"))
async def language_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if not text or len(text) > 100:
        await message.answer(
            "نام زبان باید بین 1 تا 100 نویسه باشد. نمونه‌ها: Python، JavaScript، C++ یا Go؛ "
            "برای زبان‌های دیگر «زبان دیگر» را انتخاب کن.",
            parse_mode="HTML",
            reply_markup=onboarding_keyboard("language"),
        )
        return
    language = normalize_programming_language(text)
    if not language:
        await message.answer(
            "این نام در فهرست زبان‌های شناخته‌شده نیست. نمونه‌ها: Python، JavaScript، C++، Go و Rust. "
            "اگر زبان دیگری مدنظرت است، «زبان دیگر» را انتخاب کن.",
            parse_mode="HTML",
            reply_markup=onboarding_keyboard("language"),
        )
        return
    await _save_step(message, state, "primary_language", language, Onboarding.experience, "experience")


@router.message(StateFilter(Onboarding.language_custom), F.text & ~F.text.startswith("/"))
async def custom_language_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    language = normalize_programming_language(text)
    if language:
        await _save_step(message, state, "primary_language", language, Onboarding.experience, "experience")
        return
    language = normalize_programming_language(text, allow_custom=True)
    if not language:
        await message.answer(
            "نتوانستم این نام را به‌عنوان زبان برنامه‌نویسی تشخیص بدهم. املای آن را بررسی کن؛ مثلاً Julia، Elixir یا Crystal.",
            parse_mode="HTML",
            reply_markup=onboarding_keyboard("language_custom"),
        )
        return
    await state.update_data(language_candidate=language)
    await state.set_state(Onboarding.language_confirm)
    confirmation_message = await message.answer(
        format_language_confirmation(language),
        parse_mode="HTML",
        reply_markup=language_confirmation_keyboard(),
    )
    await _remember_language_confirmation_message(state, confirmation_message)


@router.message(StateFilter(Onboarding.language_confirm))
async def reject_unconfirmed_language_text(message: Message, state: FSMContext):
    response_message = await message.answer(
        "برای ثبت این نام، دکمهٔ «تأیید» را بزن؛ اگر اشتباه است، «بازگشت» را انتخاب کن.",
        parse_mode="HTML",
        reply_markup=language_confirmation_keyboard(),
    )
    await _remember_language_confirmation_message(state, response_message)


@router.callback_query(F.data.in_({"onboarding:language:confirm", "onboarding:language:back"}))
async def confirm_custom_language_callback(query: CallbackQuery, state: FSMContext):
    if not query.message or not hasattr(query.message, "answer"):
        await query.answer("این پیام دیگر در دسترس نیست. از /start برای ادامه استفاده کن.", show_alert=True)
        return
    if await state.get_state() != Onboarding.language_confirm.state:
        await query.answer("این گزینه منقضی شده است. مرحلهٔ فعلی را ادامه بده.", show_alert=True)
        return
    data = await state.get_data()
    expected_message_id = data.get("language_confirmation_message_id")
    if expected_message_id is not None and query.message.message_id != expected_message_id:
        await query.answer("این تأیید متعلق به نام زبان قبلی است.", show_alert=True)
        return
    await query.answer()
    if query.data == "onboarding:language:back":
        await state.update_data(
            language_candidate=None,
            language_confirmation_message_id=None,
        )
        await state.set_state(Onboarding.language_custom)
        await _send_step(query.message, "language_custom", custom=True)
        return

    candidate = (await state.get_data()).get("language_candidate")
    if not candidate:
        await state.set_state(Onboarding.language_custom)
        await _send_step(query.message, "language_custom", custom=True)
        return
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if user_id is None:
        await query.message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. یک‌بار دیگر /start را بزن.")
        return
    try:
        await update_user_field(user_id, "primary_language", candidate)
    except Exception:
        logger.exception("Could not save confirmed custom language user_id=%s", user_id)
        retry_message = await query.message.answer(
            "<b>ذخیرهٔ زبان انجام نشد.</b> نام انتخاب‌شده حفظ شده؛ دوباره «تأیید» را بزن.",
            parse_mode="HTML",
            reply_markup=language_confirmation_keyboard(),
        )
        await _remember_language_confirmation_message(state, retry_message)
        return
    await state.set_data({})
    await state.set_state(Onboarding.experience)
    await _send_step(query.message, "experience")

@router.message(StateFilter(Onboarding.experience), F.text & ~F.text.startswith("/"))
async def experience_handler(message: Message, state: FSMContext):
    text_norm = _experience_value((message.text or "").strip())
    if text_norm is None:
        await message.answer(
            "سطح تجربه را از بین گزینه‌های نمایش‌داده‌شده انتخاب کن؛ اگر مطمئن نیستی، نزدیک‌ترین گزینه به تجربهٔ فعلی‌ات را بزن.",
            parse_mode="HTML",
            reply_markup=experience_keyboard(),
        )
        return
    await _save_step(message, state, "experience_level", text_norm, Onboarding.goal, "goal")


@router.callback_query(F.data.startswith("onboarding:experience:"))
async def experience_callback(query: CallbackQuery, state: FSMContext):
    value = (query.data or "").removeprefix("onboarding:experience:")
    if not query.message or not hasattr(query.message, "answer"):
        await query.answer("این پیام دیگر در دسترس نیست. از /start برای ادامه استفاده کن.", show_alert=True)
        return
    if await state.get_state() != Onboarding.experience.state:
        await query.answer("این گزینه منقضی شده است. مرحلهٔ فعلی را ادامه بده.", show_alert=True)
        return
    if value not in EXPERIENCE_LEVELS:
        await query.answer("این گزینه معتبر نیست. یکی از سطح‌های نمایش‌داده‌شده را انتخاب کن.", show_alert=True)
        return

    await query.answer()
    user_id = getattr(getattr(query, "from_user", None), "id", None)
    if user_id is None:
        await query.message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. یک‌بار دیگر /start را بزن.")
        return
    try:
        await update_user_field(user_id, "experience_level", value)
    except Exception:
        logger.exception("Could not save onboarding field=experience_level user_id=%s", user_id)
        await query.message.answer(
            "<b>ذخیره انجام نشد.</b> سطح را دوباره انتخاب کن تا تلاش کنم.",
            parse_mode="HTML",
            reply_markup=experience_keyboard(),
        )
        return
    await state.set_data({})
    await state.set_state(Onboarding.goal)
    await _send_step(query.message, "goal")


@router.callback_query(F.data.in_({"onboarding:back", "onboarding:cancel"}))
async def onboarding_navigation_callback(query: CallbackQuery, state: FSMContext):
    if not query.message or not hasattr(query.message, "answer"):
        await query.answer("این پیام دیگر در دسترس نیست. از /start برای ادامه استفاده کن.", show_alert=True)
        return
    current = await state.get_state()
    if query.data == "onboarding:cancel" and current in {item.state for item in ONBOARDING_ALL_STATES}:
        await query.answer()
        await state.clear()
        await query.message.answer(
            "ثبت پروفایل لغو شد. اطلاعات ذخیره‌شده باقی ماند؛ هر زمان آماده بودی /start را بزن.",
            reply_markup=main_menu_keyboard(),
        )
        return
    if current != Onboarding.experience.state:
        await query.answer("این گزینه منقضی شده است. مرحلهٔ فعلی را ادامه بده.", show_alert=True)
        return
    await query.answer()
    await state.set_data({})
    await state.set_state(Onboarding.language)
    await _send_step(query.message, "language")


@router.message(StateFilter(Onboarding.goal), F.text & ~F.text.startswith("/"))
async def goal_handler(message: Message, state: FSMContext):
    goal_text = (message.text or "").strip()
    await state.update_data(goal_retry_value=None)
    if not goal_text:
        await message.answer(
            "هنوز هدفت را ننوشته‌ای. یکی از گزینه‌ها را انتخاب کن یا «هدف شخصی» را بزن و توضیح بده.",
            parse_mode="HTML",
            reply_markup=onboarding_keyboard("goal"),
        )
        return
    if len(goal_text) > 300:
        await message.answer(
            "متن هدف بیش از ۳۰۰ نویسه است. لطفاً آن را کوتاه‌تر و دقیق‌تر بنویس.",
            parse_mode="HTML",
            reply_markup=onboarding_keyboard("goal"),
        )
        return

    normalized = _normalize_choice(goal_text)
    if normalized == _normalize_choice(CUSTOM_GOAL_BUTTON):
        await state.update_data(goal_custom=True, goal_pending_clarification=None)
        await _send_step(message, "goal", custom=True)
        return

    data = await state.get_data()
    pending = data.get("goal_pending_clarification")
    clarification = CLARIFICATION_CHOICES.get(goal_text)
    if clarification:
        if not pending:
            await message.answer(
                "اول هدفت را در یک جمله بنویس؛ بعد می‌توانیم مسیر مناسب را با هم دقیق‌تر کنیم.",
                parse_mode="HTML",
                reply_markup=onboarding_keyboard("goal"),
            )
            return
        goal_text = _clarified_goal(pending, clarification)
    elif pending:
        if is_broad_goal(goal_text):
            await message.answer(
                "هنوز مشخص نیست دقیقاً کدام مسیر را می‌خواهی. یکی از گزینه‌ها را انتخاب کن یا هدفت را با جزئیات بیشتری بنویس.",
                parse_mode="HTML",
                reply_markup=goal_clarification_keyboard(),
            )
            return
        goal_text = _clarified_goal(pending, goal_text)
    elif normalized in {_normalize_choice(label) for label in GOAL_CHOICES}:
        goal_text = next(value for label, value in GOAL_CHOICES.items() if _normalize_choice(label) == normalized)
    else:
        broad_kind = is_broad_goal(goal_text)
        if broad_kind:
            await state.update_data(
                goal_pending_clarification=goal_text,
                goal_clarification_kind=broad_kind,
                goal_custom=False,
            )
            await _send_step(message, "goal", clarification=broad_kind)
            return

    if len(goal_text) > 300:
        data = await state.get_data()
        await message.answer(
            "ترکیب این هدف بیش از ۳۰۰ نویسه می‌شود. گزینهٔ کوتاه‌تری انتخاب کن یا توضیحت را خلاصه‌تر بنویس.",
            parse_mode="HTML",
            reply_markup=_keyboard_for_step("goal", clarification=bool(data.get("goal_pending_clarification"))),
        )
        return
    await _complete_goal(message, state, goal_text)


async def _complete_goal(message: Message, state: FSMContext, goal_text: str):
    try:
        user = await update_user_field(message.from_user.id, "goal", goal_text)
    except Exception:
        logger.exception("Could not save onboarding field=goal user_id=%s", message.from_user.id)
        data = await state.get_data()
        await state.update_data(goal_retry_value=goal_text)
        await message.answer(
            "<b>پروفایل هنوز تکمیل نشده است.</b> ذخیرهٔ هدف انجام نشد، اما اطلاعات قبلی حفظ شده. دوباره تلاش کن تا هدفت ثبت شود.",
            parse_mode="HTML",
            reply_markup=goal_retry_keyboard(),
        )
        return
    await state.clear()
    await message.answer(
        f"<b>✅ پروفایلت تکمیل شد.</b>\n\n{format_profile(user)}\n\n"
        "از منوی پایین می‌توانی تمرین روزانه بگیری، کدت را بررسی کنی، مسیر یادگیری بسازی و پیشرفتت را دنبال کنی.",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(),
    )


@router.callback_query(F.data == "onboarding:goal:retry")
async def retry_goal_save_callback(query: CallbackQuery, state: FSMContext):
    if not query.message or not hasattr(query.message, "answer"):
        await query.answer("این پیام دیگر در دسترس نیست. از /start برای ادامه استفاده کن.", show_alert=True)
        return
    if await state.get_state() != Onboarding.goal.state:
        await query.answer("این تلاش دوباره منقضی شده است. مرحلهٔ فعلی را ادامه بده.", show_alert=True)
        return
    goal_text = (await state.get_data()).get("goal_retry_value")
    if not goal_text:
        await query.answer("پاسخی برای تکرار پیدا نشد. هدفت را دوباره بفرست.", show_alert=True)
        return
    await query.answer()
    await _complete_goal(query.message, state, goal_text)


@router.message(StateFilter(*ONBOARDING_ALL_STATES), ~F.text)
async def reject_non_text_onboarding_input(message: Message, state: FSMContext):
    current = await state.get_state()
    step = "language_confirm" if current == Onboarding.language_confirm.state else "language_custom" if current == Onboarding.language_custom.state else "language" if current == Onboarding.language.state else "experience" if current == Onboarding.experience.state else "goal"
    data = await state.get_data()
    clarification = data.get("goal_clarification_kind") if step == "goal" else False
    response_message = await message.answer(
        "برای این مرحله از دکمه‌های نمایش‌داده‌شده استفاده کن یا پاسخ متنی بفرست.",
        parse_mode="HTML",
        reply_markup=_keyboard_for_step(step, clarification=clarification),
    )
    if step == "language_confirm":
        await _remember_language_confirmation_message(state, response_message)
