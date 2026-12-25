"""Transactional project lifecycle and evidence-backed milestone progress."""

from django.db import transaction
from django.utils import timezone
from urllib.parse import urlsplit

from bot.models import BotUser, ProjectMilestone, UserProject
from bot.project_templates import get_template, get_templates_for_language


MAX_EVIDENCE_LENGTH = 1500
MIN_EVIDENCE_LENGTH = 20


class ProjectLearningError(ValueError):
    """Base error for a project workflow that cannot be completed."""


class ProjectNotFoundError(ProjectLearningError):
    """The requested project does not belong to the requesting user."""


class ProjectTransitionError(ProjectLearningError):
    """The requested project or milestone state transition is invalid."""


def _template_snapshot(template) -> dict:
    return {
        "template_key": template.key,
        "template_version": template.version,
        "title": template.title,
        "description": template.description,
        "language": template.language,
        "estimated_hours": template.estimated_hours,
        "recommended_levels": list(template.recommended_levels),
        "milestones": [
            {
                "key": milestone.key,
                "title": milestone.title,
                "description": milestone.description,
                "deliverable": milestone.deliverable,
                "acceptance_criteria": list(milestone.acceptance_criteria),
                "skill_keys": list(milestone.skill_keys),
                "evidence_guidance": milestone.evidence_guidance,
            }
            for milestone in template.milestones
        ],
    }


def _project_milestone_defaults(milestone, position: int) -> dict:
    return {
        "milestone_key": milestone.key,
        "title": milestone.title,
        "description": milestone.description,
        "deliverable": milestone.deliverable,
        "acceptance_criteria": list(milestone.acceptance_criteria),
        "evidence_guidance": milestone.evidence_guidance,
        "position": position,
    }


def get_available_project_templates_sync(telegram_id: int):
    user = BotUser.objects.filter(telegram_id=telegram_id).only("primary_language").first()
    if user is None:
        return None
    return get_templates_for_language(user.primary_language)


@transaction.atomic
def start_project_sync(telegram_id: int, template_key: str) -> UserProject | None:
    """Create a user-owned template snapshot; repeated starts reuse the active copy."""
    user = BotUser.objects.select_for_update().filter(telegram_id=telegram_id).first()
    if user is None:
        return None

    template = get_template(template_key)
    available_keys = {
        item.key for item in get_templates_for_language(user.primary_language)
    }
    if template.key not in available_keys:
        raise ProjectTransitionError(
            "این پروژه برای زبان ثبت‌شده در پروفایلت در دسترس نیست."
        )

    project, created = UserProject.objects.get_or_create(
        user=user,
        template_key=template.key,
        status="active",
        defaults={
            "template_version": template.version,
            "title": template.title,
            "description": template.description,
            "language": user.primary_language or template.language,
            "project_snapshot": _template_snapshot(template),
        },
    )
    if created:
        ProjectMilestone.objects.bulk_create([
            ProjectMilestone(
                project=project,
                **_project_milestone_defaults(milestone, position),
            )
            for position, milestone in enumerate(template.milestones)
        ])
    return project


def get_user_projects_sync(telegram_id: int, status: str | None = None):
    queryset = UserProject.objects.filter(user__telegram_id=telegram_id).prefetch_related("milestones")
    if status is not None:
        if status not in {"active", "completed"}:
            raise ValueError("Invalid project status.")
        queryset = queryset.filter(status=status)
    return list(queryset.order_by("-created_at", "-id"))


def get_project_sync(telegram_id: int, project_id: int) -> UserProject | None:
    if isinstance(project_id, bool) or not isinstance(project_id, int) or project_id <= 0:
        return None
    return (
        UserProject.objects.filter(user__telegram_id=telegram_id, pk=project_id)
        .prefetch_related("milestones")
        .first()
    )


@transaction.atomic
def start_project_milestone_sync(
    telegram_id: int,
    project_id: int,
    milestone_id: int,
) -> ProjectMilestone:
    project = (
        UserProject.objects.select_for_update()
        .filter(user__telegram_id=telegram_id, pk=project_id)
        .first()
    )
    if project is None:
        raise ProjectNotFoundError("این پروژه در حساب کاربری‌ات پیدا نشد.")
    if project.status != "active":
        raise ProjectTransitionError("این پروژه قبلاً تکمیل شده است.")

    milestone = (
        ProjectMilestone.objects.select_for_update()
        .filter(project=project, pk=milestone_id)
        .first()
    )
    if milestone is None:
        raise ProjectNotFoundError("این مرحله متعلق به پروژهٔ انتخاب‌شده نیست.")
    if milestone.status == "completed":
        raise ProjectTransitionError("این مرحله قبلاً تکمیل شده است.")
    if ProjectMilestone.objects.filter(
        project=project,
        status="in_progress",
    ).exclude(pk=milestone.pk).exists():
        raise ProjectTransitionError("مرحلهٔ دیگری از این پروژه در حال انجام است.")
    if ProjectMilestone.objects.filter(
        project=project,
        position__lt=milestone.position,
    ).exclude(status="completed").exists():
        raise ProjectTransitionError("برای شروع این مرحله، ابتدا مرحله‌های قبلی را تکمیل کن.")

    if milestone.status == "pending":
        milestone.status = "in_progress"
        milestone.save(update_fields=("status", "updated_at"))
    return milestone


def _normalize_evidence(evidence: str, evidence_type: str) -> str:
    allowed_types = {"text", "repository", "demo"}
    if not isinstance(evidence_type, str) or evidence_type not in allowed_types:
        raise ProjectTransitionError("نوع مدرک انتخاب‌شده معتبر نیست؛ دوباره یکی از گزینه‌ها را انتخاب کن.")
    if not isinstance(evidence, str):
        raise ProjectTransitionError("مدرک را به‌صورت متن یا لینک ارسال کن.")
    normalized = evidence.strip()
    if len(normalized) < MIN_EVIDENCE_LENGTH:
        raise ProjectTransitionError("مدرک خیلی کوتاه است؛ جزئیات بیشتری بنویس یا لینک کامل را بفرست.")
    if len(normalized) > MAX_EVIDENCE_LENGTH:
        raise ProjectTransitionError(f"مدرک نباید بیشتر از {MAX_EVIDENCE_LENGTH} نویسه باشد.")

    if evidence_type in {"repository", "demo"}:
        if any(character.isspace() for character in normalized):
            raise ProjectTransitionError("لینک نباید فاصله یا خط جدید داشته باشد؛ آدرس را دوباره بررسی کن.")
        try:
            parsed = urlsplit(normalized)
            _ = parsed.port
        except ValueError as exc:
            raise ProjectTransitionError("ساختار لینک معتبر نیست؛ آدرس را دوباره بررسی کن.") from exc
        host = (parsed.hostname or "").casefold()
        if (
            parsed.scheme != "https"
            or not host
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ProjectTransitionError("لینک باید کامل و با https:// شروع شود.")
        path_parts = [part for part in parsed.path.split("/") if part]
        if evidence_type == "repository":
            if host not in {"github.com", "gitlab.com", "bitbucket.org"} or len(path_parts) < 2:
                raise ProjectTransitionError(
                    "لینک مخزن معتبر نیست. آدرس کامل یک مخزن GitHub، GitLab یا Bitbucket را بفرست."
                )
        elif "." not in host or host in {"localhost", "example.com"}:
            raise ProjectTransitionError("لینک نسخهٔ نمایشی باید دامنه داشته باشد و با https:// شروع شود.")
    return normalized


@transaction.atomic
def complete_project_milestone_sync(
    telegram_id: int,
    project_id: int,
    milestone_id: int,
    evidence: str,
    evidence_type: str = "text",
) -> dict:
    normalized_evidence = _normalize_evidence(evidence, evidence_type)
    project = (
        UserProject.objects.select_for_update()
        .filter(user__telegram_id=telegram_id, pk=project_id)
        .first()
    )
    if project is None:
        raise ProjectNotFoundError("این پروژه در حساب کاربری‌ات پیدا نشد.")
    milestone = (
        ProjectMilestone.objects.select_for_update()
        .filter(project=project, pk=milestone_id)
        .first()
    )
    if milestone is None:
        raise ProjectNotFoundError("این مرحله متعلق به پروژهٔ انتخاب‌شده نیست.")
    if milestone.status == "completed":
        return {
            "status": "already_completed",
            "project": project,
            "milestone": milestone,
            "project_completed": project.status == "completed",
        }
    if project.status != "active":
        raise ProjectTransitionError("این پروژه قبلاً تکمیل شده است.")
    if milestone.status != "in_progress":
        raise ProjectTransitionError("برای ثبت خروجی، ابتدا همین مرحله را شروع کن.")
    if ProjectMilestone.objects.filter(
        project=project,
        position__lt=milestone.position,
    ).exclude(status="completed").exists():
        raise ProjectTransitionError("ترتیب مرحله‌ها تغییر کرده است؛ پروژه را دوباره باز کن.")

    completed_at = timezone.now()
    milestone.status = "completed"
    milestone.evidence = normalized_evidence
    milestone.evidence_type = evidence_type
    milestone.completed_at = completed_at
    milestone.save(update_fields=("status", "evidence", "evidence_type", "completed_at", "updated_at"))

    has_remaining = ProjectMilestone.objects.filter(project=project).exclude(status="completed").exists()
    if not has_remaining:
        project.status = "completed"
        project.completed_at = completed_at
        project.save(update_fields=("status", "completed_at", "updated_at"))

    return {
        "status": "completed",
        "project": project,
        "milestone": milestone,
        "project_completed": project.status == "completed",
    }


@transaction.atomic
def replace_project_milestone_evidence_sync(
    telegram_id: int,
    project_id: int,
    milestone_id: int,
    evidence: str,
    evidence_type: str = "text",
) -> ProjectMilestone:
    """Replace evidence on an already completed milestone without changing progress."""
    normalized_evidence = _normalize_evidence(evidence, evidence_type)
    project = (
        UserProject.objects.select_for_update()
        .filter(user__telegram_id=telegram_id, pk=project_id)
        .first()
    )
    if project is None:
        raise ProjectNotFoundError("این پروژه در حساب کاربری‌ات پیدا نشد.")
    milestone = (
        ProjectMilestone.objects.select_for_update()
        .filter(project=project, pk=milestone_id)
        .first()
    )
    if milestone is None:
        raise ProjectNotFoundError("این مرحله متعلق به پروژهٔ انتخاب‌شده نیست.")
    if milestone.status != "completed":
        raise ProjectTransitionError("فقط مدرک مرحلهٔ تکمیل‌شده را می‌توان ویرایش کرد.")

    milestone.evidence = normalized_evidence
    milestone.evidence_type = evidence_type
    milestone.save(update_fields=("evidence", "evidence_type", "updated_at"))
    return milestone



def get_user_projects_page_sync(
    telegram_id: int,
    *,
    offset: int = 0,
    page_size: int = 5,
) -> dict:
    """Return one stable page of a user's project history."""
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("Project history offset must be a non-negative integer.")
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or not 1 <= page_size <= 20
    ):
        raise ValueError("Project history page size must be between 1 and 20.")

    queryset = UserProject.objects.filter(
        user__telegram_id=telegram_id,
    ).order_by("-created_at", "-id")
    total = queryset.count()
    offset = (offset // page_size) * page_size
    if total:
        last_page_offset = ((total - 1) // page_size) * page_size
        offset = min(offset, last_page_offset)
    else:
        offset = 0

    projects = list(
        queryset.prefetch_related("milestones")[offset:offset + page_size]
    )
    return {
        "projects": projects,
        "total": total,
        "offset": offset,
        "page_size": page_size,
    }
