"""Versioned, curated project-based learning templates.

Project definitions are trusted application data. A learner's project and milestone
records are snapshots, so template edits never rewrite work already in progress.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from collections.abc import Mapping

from bot.roadmap_templates import SKILLS

_STABLE_KEY = re.compile(r"^[a-z][a-z0-9_]{1,79}$")
_TEMPLATE_KEY = re.compile(r"^[a-z][a-z0-9_]{1,50}$")
_ALLOWED_LEVELS = frozenset({"junior", "mid", "senior"})


@dataclass(frozen=True)
class ProjectMilestoneTemplate:
    key: str
    title: str
    description: str
    deliverable: str
    acceptance_criteria: tuple[str, ...]
    skill_keys: tuple[str, ...] = ()
    evidence_guidance: str = ""


@dataclass(frozen=True)
class ProjectTemplate:
    key: str
    version: int
    title: str
    description: str
    language: str
    recommended_levels: tuple[str, ...]
    estimated_hours: int
    milestones: tuple[ProjectMilestoneTemplate, ...]


TEMPLATES: dict[str, ProjectTemplate] = {
    "backend_task_api": ProjectTemplate(
        key="backend_task_api",
        version=2,
        title="Task Management REST API",
        description=(
            "Build a production-minded task management API in your primary language "
            "and framework. The project moves from requirements and data design to "
            "authenticated endpoints, automated tests, and usable documentation."
        ),
        language="Any language",
        recommended_levels=("junior", "mid", "senior"),
        estimated_hours=10,
        milestones=(
            ProjectMilestoneTemplate(
                key="api_contract",
                title="Define the API contract",
                description=(
                    "Define the problem, resources, request/response shapes, and "
                    "error behavior before implementing endpoints."
                ),
                deliverable="A concise requirements document or API contract.",
                acceptance_criteria=(
                    "Identify the main resource and its required fields.",
                    "Specify the HTTP methods and status codes for each endpoint.",
                    "Document input validation and at least three error cases.",
                ),
                evidence_guidance="یک سند کوتاه یا لینک مخزن بفرست که منابع API، مسیرها، متدها، ساختار درخواست و پاسخ و خطاهای مهم را نشان بدهد.",
                skill_keys=("programming_fundamentals", "http", "rest_api_design"),
            ),
            ProjectMilestoneTemplate(
                key="data_and_crud",
                title="Implement persistence and CRUD",
                description=(
                    "Create the data model and implement create, list, detail, update, "
                    "and delete operations with consistent validation."
                ),
                deliverable="A working API with persistent task records.",
                acceptance_criteria=(
                    "Persist records using a database rather than process memory.",
                    "Implement create, list, detail, update, and delete operations.",
                    "Validate required fields and handle missing records safely.",
                ),
                evidence_guidance="لینک مخزن یا Commit مربوط به مدل‌ها و عملیات CRUD را بفرست؛ در صورت نیاز، توضیح بده هر عملیات را چطور آزمایش کرده‌ای.",
                skill_keys=("oop", "sql", "rest_api_design"),
            ),
            ProjectMilestoneTemplate(
                key="auth_and_permissions",
                title="Add authentication and permissions",
                description=(
                    "Protect the API and make sure each user can access only the "
                    "records they are allowed to manage."
                ),
                deliverable="Authenticated endpoints with ownership-aware access rules.",
                acceptance_criteria=(
                    "Require authentication for protected operations.",
                    "Prevent one user from reading or changing another user's records.",
                    "Keep credentials and secret values out of source control.",
                ),
                evidence_guidance="لینک مخزن یا Commit بخش احراز هویت و سطح دسترسی را بفرست و توضیح بده چطور مطمئن شدی کاربر به داده‌های دیگران دسترسی ندارد.",
                skill_keys=("authentication", "rest_api_design"),
            ),
            ProjectMilestoneTemplate(
                key="automated_tests",
                title="Cover behavior with automated tests",
                description=(
                    "Test normal flows and failure cases, including permissions and "
                    "invalid input."
                ),
                deliverable="A repeatable automated test suite.",
                acceptance_criteria=(
                    "Test successful create, read, update, and delete flows.",
                    "Test invalid input, missing records, and unauthorized access.",
                    "Run the suite from a documented command with deterministic results.",
                ),
                evidence_guidance="لینک مخزن یا Commit تست‌ها را بفرست؛ می‌توانی دستور اجرای تست و خلاصهٔ خروجی موفق آن را هم در توضیح بنویسی.",
                skill_keys=("testing",),
            ),
            ProjectMilestoneTemplate(
                key="documentation",
                title="Document and package the project",
                description=(
                    "Make the project understandable and runnable by another developer."
                ),
                deliverable="A README and API usage examples.",
                acceptance_criteria=(
                    "Document installation, configuration, and startup.",
                    "Provide example requests and expected responses.",
                    "Explain the main design decisions and known limitations.",
                ),
                evidence_guidance="لینک مخزن یا فایل README را بفرست تا راه‌اندازی، تنظیمات و نمونهٔ استفاده از پروژه مشخص باشد.",
                skill_keys=("git", "docker"),
            ),
        ),
    ),
    "python_cli_task_manager": ProjectTemplate(
        key="python_cli_task_manager",
        version=2,
        title="Python CLI Task Manager",
        description=(
            "Build a command-line task manager that demonstrates clean Python "
            "structure, input validation, persistent storage, and automated tests."
        ),
        language="Python",
        recommended_levels=("junior", "mid"),
        estimated_hours=6,
        milestones=(
            ProjectMilestoneTemplate(
                key="domain_model",
                title="Design the task model and commands",
                description=(
                    "Define a task's fields and the command-line operations a user "
                    "needs before writing the application."
                ),
                deliverable="A task model and a short command specification.",
                acceptance_criteria=(
                    "Define task ID, title, description, and completion state.",
                    "Specify add, list, update, complete, and delete commands.",
                    "Decide how invalid commands and missing task IDs are handled.",
                ),
                evidence_guidance="یک سند طراحی یا لینک مخزن بفرست که ساختار Task، فیلدها و فرمان‌های موردنیاز را توضیح بدهد.",
                skill_keys=("python_fundamentals", "oop"),
            ),
            ProjectMilestoneTemplate(
                key="cli_operations",
                title="Implement the command-line workflow",
                description=(
                    "Implement the commands and keep input parsing separate from "
                    "task-management behavior."
                ),
                deliverable="A working CLI supporting the documented operations.",
                acceptance_criteria=(
                    "Support adding, listing, updating, completing, and deleting tasks.",
                    "Reject empty titles and invalid task IDs with useful messages.",
                    "Keep the main command flow readable and split into focused functions.",
                ),
                evidence_guidance="لینک مخزن یا Commit پیاده‌سازی فرمان‌های CLI را بفرست؛ می‌توانی چند نمونه ورودی و خروجی را هم توضیح بدهی.",
                skill_keys=("python_fundamentals", "oop"),
            ),
            ProjectMilestoneTemplate(
                key="file_persistence",
                title="Persist tasks safely",
                description=(
                    "Save task data between runs and handle missing or malformed "
                    "storage files without crashing."
                ),
                deliverable="A persistence layer with a documented data format.",
                acceptance_criteria=(
                    "Load existing tasks on startup and save changes.",
                    "Create the storage file when it does not exist.",
                    "Handle malformed data and file errors predictably.",
                ),
                evidence_guidance="لینک مخزن یا Commit لایهٔ ذخیره‌سازی را بفرست؛ اگر تستی برای بارگذاری و ذخیره‌سازی داری، نتیجه‌اش را هم ذکر کن.",
                skill_keys=("python_fundamentals", "testing"),
            ),
            ProjectMilestoneTemplate(
                key="tests_and_readme",
                title="Add tests and usage documentation",
                description=(
                    "Protect important behavior with tests and explain how another "
                    "developer can install and run the tool."
                ),
                deliverable="Automated tests and a README.",
                acceptance_criteria=(
                    "Test normal operations and important invalid-input cases.",
                    "Use temporary storage in tests so tests do not alter real user data.",
                    "Document setup, commands, and example usage.",
                ),
                evidence_guidance="لینک مخزن یا Commit تست‌ها و README را بفرست؛ دستور اجرای تست و نتیجهٔ آن را هم بنویس.",
                skill_keys=("testing", "git"),
            ),
        ),
    ),
    "django_rest_api": ProjectTemplate(
        key="django_rest_api",
        version=2,
        title="Django REST Inventory API",
        description=(
            "Build an inventory API with Django REST Framework, relational data, "
            "authentication, permissions, validation, and regression tests."
        ),
        language="Python",
        recommended_levels=("mid", "senior"),
        estimated_hours=14,
        milestones=(
            ProjectMilestoneTemplate(
                key="domain_and_schema",
                title="Model the inventory domain",
                description=(
                    "Design products, categories, and stock movements with explicit "
                    "relationships and database constraints."
                ),
                deliverable="Django models and an initial schema migration.",
                acceptance_criteria=(
                    "Define products and categories with appropriate relationships.",
                    "Add field validation and database constraints for essential invariants.",
                    "Create and apply migrations without resetting existing data.",
                ),
                evidence_guidance="لینک مخزن یا Migration مربوط به مدل‌ها را بفرست؛ توضیح بده روابط و محدودیت‌های اصلی چطور اعمال شده‌اند.",
                skill_keys=("django", "sql", "postgresql"),
            ),
            ProjectMilestoneTemplate(
                key="api_endpoints",
                title="Build the REST endpoints",
                description=(
                    "Implement serializers and endpoints for listing, creating, "
                    "updating, and retrieving inventory records."
                ),
                deliverable="A working set of documented REST endpoints.",
                acceptance_criteria=(
                    "Use serializers to validate incoming data.",
                    "Return appropriate HTTP status codes and consistent error responses.",
                    "Support filtering or pagination for collection endpoints.",
                ),
                evidence_guidance="لینک مخزن یا Commit endpointها را بفرست؛ چند مسیر مهم و نمونهٔ پاسخ را هم معرفی کن.",
                skill_keys=("django_rest_framework", "rest_api_design", "http"),
            ),
            ProjectMilestoneTemplate(
                key="permissions",
                title="Secure access and stock operations",
                description=(
                    "Apply authentication and object-level permissions, and protect "
                    "stock changes from invalid or unauthorized updates."
                ),
                deliverable="Authenticated API operations with tested permissions.",
                acceptance_criteria=(
                    "Require authentication where appropriate.",
                    "Enforce object-level access rules.",
                    "Validate stock changes so quantities cannot become invalid.",
                ),
                evidence_guidance="لینک مخزن یا Commit بخش احراز هویت و مجوزها را بفرست و توضیح بده دسترسی‌های غیرمجاز چطور مسدود می‌شوند.",
                skill_keys=("authentication", "django"),
            ),
            ProjectMilestoneTemplate(
                key="api_test_suite",
                title="Build the API regression suite",
                description=(
                    "Test serializer behavior, endpoint responses, permissions, and "
                    "database invariants."
                ),
                deliverable="A repeatable API test suite.",
                acceptance_criteria=(
                    "Test successful and invalid create/update requests.",
                    "Test unauthenticated and unauthorized requests.",
                    "Test the important database and stock invariants.",
                ),
                evidence_guidance="لینک مخزن یا Commit تست‌های API را بفرست؛ دستور اجرا و نتیجهٔ تست‌های موفق/ناموفق را هم ذکر کن.",
                skill_keys=("testing",),
            ),
            ProjectMilestoneTemplate(
                key="developer_docs",
                title="Document local setup and API usage",
                description=(
                    "Prepare the application for another developer to run and inspect."
                ),
                deliverable="A README with setup steps and API examples.",
                acceptance_criteria=(
                    "Document environment variables and local setup.",
                    "Include representative request and response examples.",
                    "Explain migration and test commands.",
                ),
                evidence_guidance="لینک مخزن یا README را بفرست و مطمئن شو راه‌اندازی، متغیرهای محیطی و فرمان‌های تست در آن نوشته شده‌اند.",
                skill_keys=("git", "docker"),
            ),
        ),
    ),
}


class ProjectTemplateValidationError(ValueError):
    """Raised when a curated project template is internally inconsistent."""


def validate_template(template: ProjectTemplate) -> None:
    if not isinstance(template, ProjectTemplate):
        raise ProjectTemplateValidationError("Invalid project template type.")
    if not isinstance(template.key, str) or not _TEMPLATE_KEY.fullmatch(template.key):
        raise ProjectTemplateValidationError("Project template key is invalid.")
    if isinstance(template.version, bool) or not isinstance(template.version, int) or not 1 <= template.version <= 32767:
        raise ProjectTemplateValidationError("Project template version must be between 1 and 32767.")
    if not isinstance(template.title, str) or not template.title.strip() or len(template.title) > 160:
        raise ProjectTemplateValidationError("Project template title is invalid.")
    if not isinstance(template.description, str) or not template.description.strip() or len(template.description) > 2000:
        raise ProjectTemplateValidationError("Project template description is invalid.")
    if not isinstance(template.language, str) or template.language not in {"Python", "Any language"}:
        raise ProjectTemplateValidationError("Project template language is not supported.")
    if (
        not isinstance(template.recommended_levels, tuple)
        or not template.recommended_levels
        or any(not isinstance(level, str) or level not in _ALLOWED_LEVELS for level in template.recommended_levels)
        or len(set(template.recommended_levels)) != len(template.recommended_levels)
    ):
        raise ProjectTemplateValidationError("Project template experience levels are invalid.")
    if isinstance(template.estimated_hours, bool) or not isinstance(template.estimated_hours, int) or not 1 <= template.estimated_hours <= 500:
        raise ProjectTemplateValidationError("Project template duration is invalid.")
    if not isinstance(template.milestones, tuple) or not 2 <= len(template.milestones) <= 12:
        raise ProjectTemplateValidationError("A project must contain between two and twelve milestones.")

    milestone_keys = set()
    for milestone in template.milestones:
        if not isinstance(milestone, ProjectMilestoneTemplate):
            raise ProjectTemplateValidationError("Project milestone definition is invalid.")
        if not isinstance(milestone.key, str) or not _STABLE_KEY.fullmatch(milestone.key) or milestone.key in milestone_keys:
            raise ProjectTemplateValidationError("Project milestone keys must be valid and unique.")
        milestone_keys.add(milestone.key)
        for value, maximum in (
            (milestone.title, 160),
            (milestone.description, 1200),
            (milestone.deliverable, 500),
        ):
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise ProjectTemplateValidationError("Project milestone text is invalid.")
        if (
            not isinstance(milestone.acceptance_criteria, tuple)
            or not 1 <= len(milestone.acceptance_criteria) <= 6
            or any(not isinstance(item, str) or not item.strip() or len(item) > 300 for item in milestone.acceptance_criteria)
        ):
            raise ProjectTemplateValidationError("Project milestone acceptance criteria are invalid.")
        if not isinstance(milestone.evidence_guidance, str) or not milestone.evidence_guidance.strip() or len(milestone.evidence_guidance) > 500:
            raise ProjectTemplateValidationError("Project milestone evidence guidance is invalid.")
        if (
            not isinstance(milestone.skill_keys, tuple)
            or any(not isinstance(key, str) or key not in SKILLS for key in milestone.skill_keys)
            or len(set(milestone.skill_keys)) != len(milestone.skill_keys)
        ):
            raise ProjectTemplateValidationError("Project milestone skill references are invalid.")


def get_template(template_key: str) -> ProjectTemplate:
    if not isinstance(template_key, str):
        raise KeyError("Unknown project template.")
    try:
        return TEMPLATES[template_key]
    except KeyError as exc:
        raise KeyError("Unknown project template.") from exc


def get_templates_for_language(language: str | None) -> tuple[ProjectTemplate, ...]:
    normalized = language.strip().casefold() if isinstance(language, str) else ""
    if normalized == "python":
        return tuple(TEMPLATES.values())
    return tuple(template for template in TEMPLATES.values() if template.language == "Any language")


def validate_all_templates(templates: Mapping[str, ProjectTemplate] = TEMPLATES) -> None:
    if not isinstance(templates, Mapping):
        raise ProjectTemplateValidationError("Project template registry must be a mapping.")
    for key, template in templates.items():
        validate_template(template)
        if key != template.key:
            raise ProjectTemplateValidationError("Project template registry key does not match its definition.")


validate_all_templates()
