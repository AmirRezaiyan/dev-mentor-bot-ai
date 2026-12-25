import logging

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from asgiref.sync import sync_to_async

from bot.project_templates import get_template
from bot.services.project_learning_service import (
    ProjectLearningError,
    complete_project_milestone_sync,
    replace_project_milestone_evidence_sync,
    get_available_project_templates_sync,
    get_project_sync,
    get_user_projects_sync,
    get_user_projects_page_sync,
    start_project_milestone_sync,
    start_project_sync,
)
from bot.states import ProjectEvidenceSubmission
from bot.ui.keyboards import (
    CANCEL_BUTTON,
    MENU_BUTTONS,
    PROJECTS_BUTTON,
    cancel_keyboard,
    main_menu_keyboard,
    project_catalog_keyboard,
    project_history_keyboard,
    project_milestone_keyboard,
    project_evidence_type_keyboard,
    project_overview_keyboard,
    project_template_keyboard,
)
from bot.ui.messages import (
    format_project_catalog,
    format_project_completion,
    format_project_milestone,
    format_project_evidence_prompt,
    format_project_overview,
    format_project_template,
    format_user_projects,
)

router = Router()
logger = logging.getLogger(__name__)


async def _show_project(message: Message, telegram_id: int, project_id: int, *, edit: bool = True):
    project = await sync_to_async(get_project_sync)(telegram_id, project_id)
    if project is None:
        await message.answer(
            "این پروژه در حساب کاربری‌ات پیدا نشد یا دیگر در دسترس نیست.",
            reply_markup=main_menu_keyboard(),
        )
        return None

    text = format_project_overview(project)
    keyboard = project_overview_keyboard(project)
    if edit:
        try:
            await message.edit_text(text, parse_mode="HTML", reply_markup=keyboard)
        except Exception:
            logger.debug("Could not edit project overview message", exc_info=True)
            await message.answer(text, parse_mode="HTML", reply_markup=keyboard)
    else:
        await message.answer(text, parse_mode="HTML", reply_markup=keyboard)
    return project


async def _show_catalog(message: Message, telegram_id: int, *, edit: bool = False):
    templates = await sync_to_async(get_available_project_templates_sync)(telegram_id)
    if templates is None:
        await message.answer(
            "برای شروع، /start را بزن و پروفایلت را تکمیل کن.",
            reply_markup=main_menu_keyboard(),
        )
        return
    projects = await sync_to_async(get_user_projects_sync)(telegram_id, status="active")
    text = format_project_catalog(templates, projects)
    keyboard = project_catalog_keyboard(templates, projects)
    if edit:
        try:
            await message.edit_text(text, parse_mode="HTML", reply_markup=keyboard)
        except Exception:
            logger.debug("Could not edit project catalog message", exc_info=True)
            await message.answer(text, parse_mode="HTML", reply_markup=keyboard)
    else:
        await message.answer(text, parse_mode="HTML", reply_markup=keyboard)


@router.message(StateFilter(None), Command("projects"))
@router.message(StateFilter(None), F.text == PROJECTS_BUTTON)
async def projects_handler(message: Message):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("شناسهٔ کاربری در دسترس نیست.")
        return
    try:
        await _show_catalog(message, telegram_id)
    except Exception:
        logger.exception("Could not load project catalog for telegram_id=%s", telegram_id)
        await message.answer(
            "فعلاً نتوانستم فهرست پروژه‌ها را بارگذاری کنم. کمی بعد دوباره تلاش کن.",
            reply_markup=main_menu_keyboard(),
        )


@router.message(StateFilter(None), Command("project"))
async def my_projects_handler(message: Message):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    if telegram_id is None:
        await message.answer("شناسهٔ کاربری در دسترس نیست.")
        return
    try:
        page = await sync_to_async(get_user_projects_page_sync)(telegram_id)
        if not page["total"]:
            await _show_catalog(message, telegram_id)
            return
        await message.answer(
            format_user_projects(
                page["projects"],
                offset=page["offset"],
                total_count=page["total"],
                page_size=page["page_size"],
            ),
            parse_mode="HTML",
            reply_markup=project_history_keyboard(
                page["projects"],
                offset=page["offset"],
                total_count=page["total"],
                page_size=page["page_size"],
            ),
        )
    except Exception:
        logger.exception("Could not load learner projects for telegram_id=%s", telegram_id)
        await message.answer(
            "فعلاً نتوانستم پروژه‌هایت را بارگذاری کنم. کمی بعد دوباره تلاش کن.",
            reply_markup=main_menu_keyboard(),
        )


@router.callback_query(StateFilter(None), F.data.startswith("pbl:history:"))
async def project_history_page_callback(query: CallbackQuery):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        offset = int((query.data or "").removeprefix("pbl:history:"))
    except (TypeError, ValueError):
        await query.answer("شمارهٔ صفحه معتبر نیست.", show_alert=True)
        return
    if offset < 0:
        await query.answer("شمارهٔ صفحه معتبر نیست.", show_alert=True)
        return
    try:
        page = await sync_to_async(get_user_projects_page_sync)(
            query.from_user.id,
            offset=offset,
        )
    except Exception:
        logger.exception("Could not load project history page for telegram_id=%s", query.from_user.id)
        await query.answer("بارگذاری تاریخچه انجام نشد؛ دوباره تلاش کن.", show_alert=True)
        return
    if not page["total"]:
        await query.answer("هنوز پروژه‌ای ثبت نکرده‌ای.")
        await _show_catalog(query.message, query.from_user.id, edit=True)
        return
    await query.answer()
    await query.message.edit_text(
        format_user_projects(
            page["projects"],
            offset=page["offset"],
            total_count=page["total"],
            page_size=page["page_size"],
        ),
        parse_mode="HTML",
        reply_markup=project_history_keyboard(
            page["projects"],
            offset=page["offset"],
            total_count=page["total"],
            page_size=page["page_size"],
        ),
    )


@router.callback_query(StateFilter(None), F.data == "pbl:catalog")
async def project_catalog_callback(query: CallbackQuery):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    await query.answer()
    await _show_catalog(query.message, query.from_user.id, edit=True)


@router.callback_query(StateFilter(None), F.data.startswith("pbl:template:"))
async def project_template_callback(query: CallbackQuery):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    template_key = (query.data or "").removeprefix("pbl:template:")
    try:
        templates = await sync_to_async(get_available_project_templates_sync)(query.from_user.id)
        template = get_template(template_key)
    except KeyError:
        await query.answer("این قالب پروژه دیگر در دسترس نیست.", show_alert=True)
        return
    if templates is None or template.key not in {item.key for item in templates}:
        await query.answer("این پروژه برای پروفایل فعلی در دسترس نیست.", show_alert=True)
        return
    await query.answer()
    await query.message.edit_text(
        format_project_template(template),
        parse_mode="HTML",
        reply_markup=project_template_keyboard(template.key),
    )


@router.callback_query(F.data.startswith("pbl:start:"))
async def project_start_callback(query: CallbackQuery, state: FSMContext):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    if await state.get_state() == ProjectEvidenceSubmission.awaiting_evidence.state:
        await query.answer("ابتدا مدرک مرحلهٔ فعلی را ارسال کن یا /cancel را بزن.", show_alert=True)
        return
    template_key = (query.data or "").removeprefix("pbl:start:")
    try:
        project = await sync_to_async(start_project_sync)(query.from_user.id, template_key)
    except (KeyError, ProjectLearningError) as exc:
        await query.answer(str(exc) or "شروع پروژه انجام نشد.", show_alert=True)
        return
    except Exception:
        logger.exception("Could not start project for telegram_id=%s", query.from_user.id)
        await query.answer("شروع پروژه انجام نشد؛ کمی بعد دوباره تلاش کن.", show_alert=True)
        return
    if project is None:
        await query.answer("پروفایل پیدا نشد. ابتدا /start را بزن.", show_alert=True)
        return
    await query.answer("پروژه آماده است.")
    await _show_project(query.message, query.from_user.id, project.pk)


@router.callback_query(StateFilter(None), F.data.startswith("pbl:project:"))
async def open_project_callback(query: CallbackQuery):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        project_id = int((query.data or "").removeprefix("pbl:project:"))
    except (TypeError, ValueError):
        await query.answer("شناسهٔ پروژه معتبر نیست.", show_alert=True)
        return
    project = await sync_to_async(get_project_sync)(query.from_user.id, project_id)
    if project is None:
        await query.answer("این پروژه در حساب کاربری‌ات پیدا نشد.", show_alert=True)
        return
    await query.answer()
    await query.message.edit_text(
        format_project_overview(project),
        parse_mode="HTML",
        reply_markup=project_overview_keyboard(project),
    )


@router.callback_query(StateFilter(None), F.data.startswith("pbl:milestone:"))
async def open_project_milestone_callback(query: CallbackQuery):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        _, _, project_id, milestone_id = (query.data or "").split(":")
        project_id, milestone_id = int(project_id), int(milestone_id)
    except (TypeError, ValueError):
        await query.answer("شناسهٔ مرحله معتبر نیست.", show_alert=True)
        return
    project = await sync_to_async(get_project_sync)(query.from_user.id, project_id)
    if project is None:
        await query.answer("این پروژه در حساب کاربری‌ات پیدا نشد.", show_alert=True)
        return
    milestones = list(project.milestones.all())
    milestone = next((item for item in milestones if item.pk == milestone_id), None)
    if milestone is None:
        await query.answer("این مرحله متعلق به پروژهٔ انتخاب‌شده نیست.", show_alert=True)
        return
    can_start = (
        milestone.status == "pending"
        and all(
            item.status == "completed"
            for item in milestones
            if item.position < milestone.position
        )
    )
    await query.answer()
    await query.message.edit_text(
        format_project_milestone(project, milestone),
        parse_mode="HTML",
        reply_markup=project_milestone_keyboard(
            project.pk,
            milestone,
            can_start=can_start,
        ),
    )


@router.callback_query(F.data.startswith("pbl:start_milestone:"))
async def start_project_milestone_callback(query: CallbackQuery, state: FSMContext):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    if await state.get_state() == ProjectEvidenceSubmission.awaiting_evidence.state:
        await query.answer("ابتدا مدرک مرحلهٔ فعلی را ارسال کن یا /cancel را بزن.", show_alert=True)
        return
    try:
        _, _, project_id, milestone_id = (query.data or "").split(":")
        project_id, milestone_id = int(project_id), int(milestone_id)
        milestone = await sync_to_async(start_project_milestone_sync)(
            query.from_user.id,
            project_id,
            milestone_id,
        )
    except ProjectLearningError as exc:
        await query.answer(str(exc), show_alert=True)
        return
    except (TypeError, ValueError):
        await query.answer("شناسهٔ مرحله معتبر نیست.", show_alert=True)
        return
    except Exception:
        logger.exception("Could not start project milestone for telegram_id=%s", query.from_user.id)
        await query.answer("شروع مرحله انجام نشد؛ دوباره تلاش کن.", show_alert=True)
        return
    project = await sync_to_async(get_project_sync)(query.from_user.id, project_id)
    if project is None:
        await query.answer("این پروژه دیگر در دسترس نیست.", show_alert=True)
        return
    await query.answer("مرحله شروع شد.")
    await query.message.edit_text(
        format_project_milestone(project, milestone),
        parse_mode="HTML",
        reply_markup=project_milestone_keyboard(project_id, milestone),
    )


@router.callback_query(F.data == "pbl:evidence_cancel")
async def cancel_project_evidence_selection(query: CallbackQuery):
    await query.answer("مدرکی ثبت نشد؛ وضعیت مرحله تغییری نکرد.")


@router.callback_query(StateFilter(None), F.data.startswith("pbl:edit_evidence:"))
async def request_project_evidence_edit_callback(query: CallbackQuery):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    try:
        _, _, project_id, milestone_id = (query.data or "").split(":")
        project_id, milestone_id = int(project_id), int(milestone_id)
    except (TypeError, ValueError):
        await query.answer("شناسهٔ مرحله معتبر نیست.", show_alert=True)
        return
    project = await sync_to_async(get_project_sync)(query.from_user.id, project_id)
    milestone = next((item for item in project.milestones.all() if item.pk == milestone_id), None) if project else None
    if milestone is None or milestone.status != "completed":
        await query.answer("مدرک فقط برای مرحلهٔ تکمیل‌شده قابل ویرایش است.", show_alert=True)
        return
    await query.answer()
    await query.message.answer(
        "<b>ویرایش مدرک مرحله</b>\n\nنوع مدرک جدید را انتخاب کن. پس از ارسال، مدرک قبلی جایگزین می‌شود و پیشرفت پروژه تغییر نمی‌کند.",
        parse_mode="HTML",
        reply_markup=project_evidence_type_keyboard(project_id, milestone_id, editing=True),
    )


@router.callback_query(StateFilter(None), F.data.startswith("pbl:submit_milestone:"))
async def request_project_milestone_evidence_callback(query: CallbackQuery, state: FSMContext):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    if await state.get_state() is not None:
        await query.answer("اول کار فعلی را تمام کن یا با دکمهٔ لغو آن را متوقف کن.", show_alert=True)
        return
    try:
        _, _, project_id, milestone_id = (query.data or "").split(":")
        project_id, milestone_id = int(project_id), int(milestone_id)
    except (TypeError, ValueError):
        await query.answer("شناسهٔ مرحله معتبر نیست.", show_alert=True)
        return
    project = await sync_to_async(get_project_sync)(query.from_user.id, project_id)
    milestone = next((item for item in project.milestones.all() if item.pk == milestone_id), None) if project else None
    if project is None or project.status != "active" or milestone is None or milestone.status != "in_progress":
        await query.answer("این مرحله در حال حاضر آمادهٔ ثبت خروجی نیست.", show_alert=True)
        return

    await query.answer()
    await query.message.answer(
        "<b>خروجی این مرحله را چطور می‌خواهی ثبت کنی؟</b>\n\n"
        "راهنمای مدرک پیشنهادی را در صفحهٔ مرحله ببین و یکی از روش‌های زیر را انتخاب کن.",
        parse_mode="HTML",
        reply_markup=project_evidence_type_keyboard(project_id, milestone_id),
    )


@router.callback_query(StateFilter(None), F.data.startswith("pbl:ev:"))
@router.callback_query(StateFilter(None), F.data.startswith("pbl:ed:"))
async def select_project_evidence_type_callback(query: CallbackQuery, state: FSMContext):
    if query.message is None:
        await query.answer("این پیام دیگر در دسترس نیست.", show_alert=True)
        return
    parts = (query.data or "").split(":")
    if len(parts) != 5:
        await query.answer("اطلاعات ثبت مدرک معتبر نیست.", show_alert=True)
        return
    is_editing = parts[1] == "ed"
    try:
        project_id, milestone_id = int(parts[2]), int(parts[3])
    except ValueError:
        await query.answer("شناسهٔ مرحله معتبر نیست.", show_alert=True)
        return
    evidence_type = {"r": "repository", "d": "demo", "t": "text"}.get(parts[4])
    if evidence_type not in {"text", "repository", "demo"}:
        await query.answer("نوع مدرک انتخاب‌شده معتبر نیست.", show_alert=True)
        return
    project = await sync_to_async(get_project_sync)(query.from_user.id, project_id)
    milestone = next((item for item in project.milestones.all() if item.pk == milestone_id), None) if project else None
    expected_status = "completed" if is_editing else "in_progress"
    if (
        milestone is None
        or milestone.status != expected_status
        or (not is_editing and project.status != "active")
    ):
        await query.answer("این مرحله دیگر در وضعیت موردنیاز برای ثبت مدرک نیست.", show_alert=True)
        return

    await state.set_state(ProjectEvidenceSubmission.awaiting_evidence)
    await state.update_data(
        project_id=project_id,
        milestone_id=milestone_id,
        evidence_type=evidence_type,
        editing_evidence=is_editing,
    )
    await query.answer()
    await query.message.answer(
        format_project_evidence_prompt(milestone, evidence_type, is_editing=is_editing),
        parse_mode="HTML",
        reply_markup=cancel_keyboard("مدرک مرحله را اینجا بفرست"),
    )


@router.message(StateFilter(ProjectEvidenceSubmission.awaiting_evidence), Command("cancel"))
@router.message(StateFilter(ProjectEvidenceSubmission.awaiting_evidence), F.text == CANCEL_BUTTON)
async def cancel_project_evidence_submission(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "ثبت مدرک لغو شد؛ وضعیت مرحله تغییر نکرد.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(StateFilter(ProjectEvidenceSubmission.awaiting_evidence))
async def submit_project_milestone_evidence(message: Message, state: FSMContext):
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)
    evidence = getattr(message, "text", None)
    if telegram_id is None:
        await message.answer("به اطلاعات حساب تلگرامت دسترسی ندارم. دوباره تلاش کن.")
        return
    if not isinstance(evidence, str):
        await message.answer("مدرک را به‌صورت متن یا لینک بفرست؛ برای لغو، /cancel را بزن.")
        return
    if evidence.strip() in MENU_BUTTONS or evidence.strip().startswith("/"):
        await message.answer("برای ثبت مدرک، متن یا لینک خروجی را بفرست. برای خروج /cancel را بزن.")
        return

    data = await state.get_data()
    try:
        project_id = int(data.get("project_id"))
        milestone_id = int(data.get("milestone_id"))
    except (TypeError, ValueError):
        await state.clear()
        await message.answer("اطلاعات این مرحله منقضی شده است. دوباره /project را باز کن.")
        return
    evidence_type = data.get("evidence_type", "text")
    is_editing = data.get("editing_evidence") is True

    try:
        if is_editing:
            await sync_to_async(replace_project_milestone_evidence_sync)(
                telegram_id,
                project_id,
                milestone_id,
                evidence,
                evidence_type,
            )
        else:
            result = await sync_to_async(complete_project_milestone_sync)(
                telegram_id,
                project_id,
                milestone_id,
                evidence,
                evidence_type,
            )
    except ProjectLearningError as exc:
        await message.answer(str(exc))
        return
    except Exception:
        logger.exception("Could not save project evidence for telegram_id=%s", telegram_id)
        await message.answer("ثبت مدرک انجام نشد و وضعیت مرحله تغییر نکرد. دوباره تلاش کن.")
        return

    await state.clear()
    project = await sync_to_async(get_project_sync)(telegram_id, project_id)
    if project is None:
        await message.answer("مدرک ثبت شد، اما پروژه دیگر در دسترس نیست.", reply_markup=main_menu_keyboard())
        return
    if is_editing:
        milestone = next((item for item in project.milestones.all() if item.pk == milestone_id), None)
        await message.answer(
            "✅ مدرک این مرحله به‌روزرسانی شد؛ وضعیت و پیشرفت پروژه بدون تغییر باقی ماند.\n\n"
            + (format_project_milestone(project, milestone) if milestone else format_project_overview(project)),
            parse_mode="HTML",
            reply_markup=project_milestone_keyboard(project_id, milestone) if milestone else project_overview_keyboard(project),
        )
        return
    if result.get("status") == "already_completed":
        milestone = next((item for item in project.milestones.all() if item.pk == milestone_id), None)
        await message.answer(
            "این مرحله قبلاً تکمیل شده بود؛ مدرک قبلی بدون تغییر باقی ماند.\n\n"
            + (format_project_milestone(project, milestone) if milestone else format_project_overview(project)),
            parse_mode="HTML",
            reply_markup=project_milestone_keyboard(project_id, milestone) if milestone else project_overview_keyboard(project),
        )
        return
    if project.status == "completed":
        await message.answer(
            format_project_completion(project),
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
        return
    await message.answer(
        "✅ خروجی ثبت شد و این مرحله به سابقهٔ پروژه‌ات اضافه شد. مرحلهٔ بعدی حالا در دسترس است.\n\n"
        + format_project_overview(project),
        parse_mode="HTML",
        reply_markup=project_overview_keyboard(project),
    )
