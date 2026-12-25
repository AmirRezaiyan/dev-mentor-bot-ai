import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from asgiref.sync import sync_to_async

from bot.models import BotUser, BotUserSkill, LearningRoadmap, RoadmapNode
from bot.roadmap_templates import get_template, select_template
from bot.services.roadmap_progress_service import (
    RoadmapTransitionError,
    complete_node,
    roadmap_completion_percentage,
    start_node,
)
from bot.services.roadmap_service import (
    create_or_replace_roadmap,
    get_active_roadmap,
)
from bot.states import RoadmapSetup
from bot.utils.submission_state import clear_active_submission_state
from bot.ui.keyboards import (
    ROADMAP_BUTTON,
    main_menu_keyboard,
    roadmap_node_keyboard,
    roadmap_overview_keyboard,
    roadmap_setup_keyboard,
    roadmap_update_confirmation_keyboard,
)
from bot.ui.messages import (
    format_roadmap_node,
    format_roadmap_overview,
    format_roadmap_setup,
)

router = Router()
logger = logging.getLogger(__name__)
ROADMAP_PAGE_SIZE = 5


@sync_to_async
def _get_user(telegram_id: int) -> BotUser | None:
    return BotUser.objects.filter(telegram_id=telegram_id).first()


@sync_to_async
def _get_known_skill_keys(user_id: int) -> set[str]:
    return set(
        BotUserSkill.objects.filter(user_id=user_id, source="self_reported").values_list(
            "skill__key", flat=True
        )
    )


@sync_to_async
def _get_active_node(user_id: int, roadmap_id: int, node_id: int) -> RoadmapNode | None:
    return (
        RoadmapNode.objects.filter(
            pk=node_id,
            roadmap_id=roadmap_id,
            roadmap__user_id=user_id,
            roadmap__status="active",
        )
        .select_related("skill", "roadmap")
        .prefetch_related("prerequisites__skill")
        .first()
    )


@sync_to_async
def _get_active_roadmap_id(user_id: int) -> int | None:
    return LearningRoadmap.objects.filter(user_id=user_id, status="active").values_list("id", flat=True).first()


async def _reply(message: Message, text: str, keyboard=None, *, parse_mode: str | None = None, edit: bool = False):
    kwargs = {"reply_markup": keyboard}
    if parse_mode:
        kwargs["parse_mode"] = parse_mode
    if edit and hasattr(message, "edit_text"):
        try:
            return await message.edit_text(text, **kwargs)
        except Exception:
            logger.exception("Could not edit roadmap message")
    return await message.answer(text, **kwargs)


async def _is_current_setup_message(query: CallbackQuery, state) -> bool:
    data = await state.get_data()
    expected_message_id = data.get("setup_message_id")
    if expected_message_id is None:
        return True
    return getattr(query.message, "message_id", None) == expected_message_id


async def _send_overview(
    message: Message,
    user_id: int,
    roadmap_id: int | None = None,
    offset: int = 0,
    *,
    edit: bool = False,
):
    user = await _get_user(user_id)
    if user is None:
        await _reply(message, "برای شروع، /start را بزن و پروفایلت را تکمیل کن.", main_menu_keyboard())
        return
    roadmap = await get_active_roadmap(user.pk)
    if roadmap is None or (roadmap_id is not None and roadmap.pk != roadmap_id):
        await _reply(message, "این مسیر دیگر فعال نیست. برای دیدن مسیر فعلی /roadmap را بزن.", main_menu_keyboard())
        return
    nodes = list(roadmap.nodes.all())
    offset = max(0, min(offset, max(0, len(nodes) - 1)))
    await _reply(
        message,
        format_roadmap_overview(roadmap, nodes),
        roadmap_overview_keyboard(roadmap.pk, nodes, offset, ROADMAP_PAGE_SIZE),
        parse_mode="HTML",
        edit=edit,
    )


async def _begin_setup(
    message: Message,
    user: BotUser,
    state,
    *,
    replacement_roadmap_id: int | None = None,
    edit: bool = False,
):
    if not (user.primary_language and user.experience_level and user.goal):
        await _reply(message, "برای ساخت مسیر، ابتدا پروفایلت را با /start کامل کن.", main_menu_keyboard())
        return
    template = select_template(user.goal, user.primary_language)
    known = await _get_known_skill_keys(user.pk)
    allowed = {node.skill_key for node in template.nodes}
    selected = known & allowed
    cleanup_result = await clear_active_submission_state(state, user.telegram_id)
    if cleanup_result is False:
        await _reply(message, "نتوانستم رزرو ارسال قبلی را آزاد کنم؛ وضعیت فعلی حفظ شد. کمی بعد دوباره تلاش کن.")
        return
    await state.clear()
    await state.set_state(RoadmapSetup.confirming_known_skills)
    await state.update_data(
        template_key=template.key,
        selected_skill_keys=sorted(selected),
        replacement_roadmap_id=replacement_roadmap_id,
    )
    setup_message = await _reply(
        message,
        format_roadmap_setup(template, selected),
        roadmap_setup_keyboard(template, selected),
        parse_mode="HTML",
        edit=edit,
    )
    setup_message_id = getattr(setup_message, "message_id", None) or getattr(message, "message_id", None)
    if setup_message_id is not None:
        await state.update_data(setup_message_id=setup_message_id)


@router.message(Command("roadmap"))
@router.message(F.text == ROADMAP_BUTTON)
async def roadmap_handler(message: Message, state):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    user = await _get_user(telegram_id)
    if user is None:
        await _reply(message, "برای شروع، /start را بزن و پروفایلت را تکمیل کن.", main_menu_keyboard())
        return
    roadmap = await get_active_roadmap(user.pk)
    if roadmap:
        await _send_overview(message, telegram_id, roadmap.pk)
        return
    await _begin_setup(message, user, state)


@router.callback_query(F.data.startswith("roadmap:skill:"))
async def toggle_known_skill_callback(query: CallbackQuery, state):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    if await state.get_state() != RoadmapSetup.confirming_known_skills.state:
        await query.answer("این مرحله منقضی شده است. /roadmap را دوباره بزن.", show_alert=True)
        return
    if not await _is_current_setup_message(query, state):
        await query.answer("این دکمه متعلق به مرحلهٔ قبلی است.", show_alert=True)
        return
    data = await state.get_data()
    try:
        template = get_template(data.get("template_key", ""))
    except Exception:
        await query.answer("قالب مسیر در دسترس نیست. /roadmap را دوباره بزن.", show_alert=True)
        return
    skill_key = (query.data or "").removeprefix("roadmap:skill:")
    if skill_key not in {node.skill_key for node in template.nodes}:
        await query.answer("این مهارت در این مسیر نیست.", show_alert=True)
        return
    selected = set(data.get("selected_skill_keys", []))
    if skill_key in selected:
        selected.remove(skill_key)
    else:
        selected.add(skill_key)
    await state.update_data(selected_skill_keys=sorted(selected))
    await query.answer()
    await _reply(
        query.message,
        format_roadmap_setup(template, selected),
        roadmap_setup_keyboard(template, selected),
        parse_mode="HTML",
        edit=True,
    )


@router.callback_query(F.data == "roadmap:generate")
async def generate_roadmap_callback(query: CallbackQuery, state):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    if await state.get_state() != RoadmapSetup.confirming_known_skills.state:
        await query.answer("این مرحله منقضی شده است. /roadmap را دوباره بزن.", show_alert=True)
        return
    if not await _is_current_setup_message(query, state):
        await query.answer("این دکمه متعلق به مرحلهٔ قبلی است.", show_alert=True)
        return
    data = await state.get_data()
    telegram_id = getattr(getattr(query, "from_user", None), "id", None)
    user = await _get_user(telegram_id) if telegram_id is not None else None
    if user is None:
        await query.answer("پروفایل پیدا نشد. ابتدا /start را بزن.", show_alert=True)
        return
    replacement_id = data.get("replacement_roadmap_id")
    active_id = await _get_active_roadmap_id(user.pk)
    if (replacement_id is None and active_id is not None) or (
        replacement_id is not None and active_id != replacement_id
    ):
        await state.clear()
        await query.answer("مسیر تغییر کرده است؛ مسیر فعلی را نمایش می‌دهم.")
        await _send_overview(query.message, telegram_id, active_id, edit=True)
        return

    await query.answer("در حال ساخت مسیر…")
    status = await query.message.answer("⏳ مسیر یادگیری را بر اساس انتخاب‌هایت آماده می‌کنم…")
    try:
        roadmap = await create_or_replace_roadmap(
            user.pk,
            template_key=data.get("template_key"),
            known_skill_keys=set(data.get("selected_skill_keys", [])),
            replacement_roadmap_id=replacement_id,
        )
    except Exception:
        logger.exception("Could not create roadmap for user_id=%s", user.pk)
        await _reply(status, "ساخت مسیر انجام نشد. انتخاب‌هایت حفظ شده؛ دوباره تأیید کن تا تلاش کنیم.")
        return
    await state.clear()
    if roadmap is None:
        await _reply(status, "این درخواست منقضی شده است. برای دیدن مسیر فعلی /roadmap را بزن.")
        return
    await _reply(status, "مسیر آماده شد.")
    await _send_overview(query.message, telegram_id, roadmap.pk, edit=True)


@router.callback_query(F.data == "roadmap:cancel_setup")
async def cancel_roadmap_setup_callback(query: CallbackQuery, state):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    if await state.get_state() != RoadmapSetup.confirming_known_skills.state:
        await query.answer("این مرحله منقضی شده است؛ وضعیت فعلی تغییر نکرد.", show_alert=True)
        return
    if not await _is_current_setup_message(query, state):
        await query.answer("این دکمه متعلق به مرحلهٔ قبلی است؛ وضعیت فعلی تغییر نکرد.", show_alert=True)
        return
    await query.answer()
    await state.clear()
    await query.message.answer("ساخت مسیر لغو شد.", reply_markup=main_menu_keyboard())


@router.callback_query(F.data.startswith("roadmap:update:"))
async def request_roadmap_update_callback(query: CallbackQuery):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    telegram_id = getattr(getattr(query, "from_user", None), "id", None)
    user = await _get_user(telegram_id) if telegram_id is not None else None
    try:
        roadmap_id = int((query.data or "").rsplit(":", 1)[1])
    except (TypeError, ValueError):
        roadmap_id = -1
    active_id = await _get_active_roadmap_id(user.pk) if user else None
    if active_id != roadmap_id:
        await query.answer("این مسیر دیگر فعال نیست.", show_alert=True)
        return
    await query.answer()
    await _reply(
        query.message,
        "به‌روزرسانی، مسیر قبلی را بایگانی می‌کند. مهارت‌های تکمیل‌شدهٔ هم‌معنا حفظ می‌شوند. ادامه می‌دهی؟",
        roadmap_update_confirmation_keyboard(roadmap_id),
        edit=True,
    )


@router.callback_query(F.data.startswith("roadmap:confirm_update:"))
async def confirm_roadmap_update_callback(query: CallbackQuery, state):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    telegram_id = getattr(getattr(query, "from_user", None), "id", None)
    user = await _get_user(telegram_id) if telegram_id is not None else None
    try:
        roadmap_id = int((query.data or "").rsplit(":", 1)[1])
    except (TypeError, ValueError):
        roadmap_id = -1
    active_id = await _get_active_roadmap_id(user.pk) if user else None
    if active_id != roadmap_id or user is None:
        await query.answer("این تأیید دیگر فعال نیست. صفحه را دوباره باز کن و تصمیم بگیر.", show_alert=True)
        return
    await query.answer()
    await _begin_setup(query.message, user, state, replacement_roadmap_id=roadmap_id, edit=True)


@router.callback_query(F.data.startswith("roadmap:page:"))
async def roadmap_page_callback(query: CallbackQuery):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        parts = (query.data or "").split(":")
        if len(parts) != 4:
            raise ValueError
        roadmap_id, offset = int(parts[2]), int(parts[3])
    except (TypeError, ValueError):
        await query.answer("این صفحه دیگر در دسترس نیست.", show_alert=True)
        return
    await query.answer()
    await _send_overview(query.message, query.from_user.id, roadmap_id, offset, edit=True)


@router.callback_query(F.data.startswith("roadmap:overview:"))
async def roadmap_overview_callback(query: CallbackQuery):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        roadmap_id = int((query.data or "").rsplit(":", 1)[1])
    except (TypeError, ValueError):
        await query.answer("این مسیر دیگر در دسترس نیست.", show_alert=True)
        return
    await query.answer()
    await _send_overview(query.message, query.from_user.id, roadmap_id, edit=True)


@router.callback_query(F.data.startswith("roadmap:node:"))
async def roadmap_node_callback(query: CallbackQuery):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        parts = (query.data or "").split(":")
        if len(parts) != 4:
            raise ValueError
        roadmap_id, node_id = int(parts[2]), int(parts[3])
    except (TypeError, ValueError):
        await query.answer("این مرحله دیگر در دسترس نیست.", show_alert=True)
        return
    user = await _get_user(query.from_user.id)
    if user is None:
        await query.answer("پروفایل پیدا نشد.", show_alert=True)
        return
    node = await _get_active_node(user.pk, roadmap_id, node_id)
    if node is None:
        await query.answer("این مرحله منقضی شده یا متعلق به مسیر فعال تو نیست.", show_alert=True)
        return
    await query.answer()
    await _reply(query.message, format_roadmap_node(node), roadmap_node_keyboard(roadmap_id, node), parse_mode="HTML", edit=True)


async def _transition_node_callback(query: CallbackQuery, *, complete: bool):
    if not query.message:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        parts = (query.data or "").split(":")
        if len(parts) != 4:
            raise ValueError
        roadmap_id, node_id = int(parts[2]), int(parts[3])
    except (TypeError, ValueError):
        await query.answer("این درخواست دیگر فعال نیست. از منوی اصلی دوباره وارد این بخش شو.", show_alert=True)
        return
    user = await _get_user(query.from_user.id)
    if user is None:
        await query.answer("پروفایل پیدا نشد.", show_alert=True)
        return
    operation = complete_node if complete else start_node
    try:
        node = await sync_to_async(operation)(user.pk, roadmap_id, node_id)
    except RoadmapTransitionError as exc:
        await query.answer(str(exc), show_alert=True)
        return
    await query.answer("مرحله تکمیل شد." if complete else "مرحله شروع شد.")
    current = await _get_active_node(user.pk, roadmap_id, node.pk)
    if current is None:
        await _send_overview(query.message, query.from_user.id, roadmap_id, edit=True)
        return
    await _reply(
        query.message,
        format_roadmap_node(current),
        roadmap_node_keyboard(roadmap_id, current),
        parse_mode="HTML",
        edit=True,
    )


@router.callback_query(F.data.startswith("roadmap:start:"))
async def start_roadmap_node_callback(query: CallbackQuery):
    await _transition_node_callback(query, complete=False)


@router.callback_query(F.data.startswith("roadmap:complete:"))
async def complete_roadmap_node_callback(query: CallbackQuery):
    await _transition_node_callback(query, complete=True)
