from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot.onboarding_data import GOAL_OPTIONS, INCOME_CLARIFICATIONS, LANGUAGE_BUTTONS

DAILY_CHALLENGE_BUTTON = "🔥 چالش روز"
SUBMIT_SOLUTION_BUTTON = "📨 ارسال راه‌حل"
PROGRESS_BUTTON = "📈 پیشرفت من"
ANALYTICS_BUTTON = "📊 تحلیل یادگیری"
PROFILE_BUTTON = "👤 پروفایل من"
ADVICE_BUTTON = "🧠 راهنمای برنامه‌نویسی"
GITHUB_BUTTON = "🔎 توضیح مخزن"
DEBUG_BUTTON = "🛠 دستیار دیباگ"
ROADMAP_BUTTON = "🧭 مسیر یادگیری"
SKILLS_BUTTON = "📊 مهارت‌ها و نقاط ضعف"
CODE_REVIEW_BUTTON = "🧪 بررسی کد"
ASSESSMENT_BUTTON = "🎯 سنجش مهارت"
REVIEW_SKILLS_BUTTON = "🔁 مرور مهارت‌ها"
PROJECTS_BUTTON = "🧱 پروژه‌های عملی"
HELP_BUTTON = "❔ راهنما"
CANCEL_BUTTON = "لغو عملیات"
BACK_BUTTON = "بازگشت"
OTHER_LANGUAGE_BUTTON = "➕ زبان دیگر"
CUSTOM_GOAL_BUTTON = "هدف شخصی"
MENU_BUTTONS = frozenset({
    DAILY_CHALLENGE_BUTTON,
    SUBMIT_SOLUTION_BUTTON,
    PROGRESS_BUTTON,
    ANALYTICS_BUTTON,
    PROFILE_BUTTON,
    ADVICE_BUTTON,
    GITHUB_BUTTON,
    DEBUG_BUTTON,
    ROADMAP_BUTTON,
    SKILLS_BUTTON,
    CODE_REVIEW_BUTTON,
    ASSESSMENT_BUTTON,
    REVIEW_SKILLS_BUTTON,
    PROJECTS_BUTTON,
    HELP_BUTTON,
})


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=DAILY_CHALLENGE_BUTTON), KeyboardButton(text=SUBMIT_SOLUTION_BUTTON)],
            [KeyboardButton(text=PROGRESS_BUTTON), KeyboardButton(text=PROFILE_BUTTON)],
            [KeyboardButton(text=ANALYTICS_BUTTON)],
            [KeyboardButton(text=ROADMAP_BUTTON)],
            [KeyboardButton(text=SKILLS_BUTTON)],
            [KeyboardButton(text=ASSESSMENT_BUTTON), KeyboardButton(text=REVIEW_SKILLS_BUTTON)],
            [KeyboardButton(text=PROJECTS_BUTTON)],
            [KeyboardButton(text=CODE_REVIEW_BUTTON)],
            [KeyboardButton(text=ADVICE_BUTTON), KeyboardButton(text=GITHUB_BUTTON)],
            [KeyboardButton(text=DEBUG_BUTTON), KeyboardButton(text=HELP_BUTTON)],
        ],
        resize_keyboard=True,
        input_field_placeholder="یک بخش را انتخاب کن",
    )


def onboarding_keyboard(step: str):
    if step == "experience":
        return experience_keyboard()
    rows = []
    if step == "language":
        rows.extend(
            [KeyboardButton(text=name) for name in LANGUAGE_BUTTONS[index:index + 2]]
            for index in range(0, len(LANGUAGE_BUTTONS), 2)
        )
        rows.append([KeyboardButton(text=OTHER_LANGUAGE_BUTTON)])
    if step == "goal":
        rows.extend(
            [KeyboardButton(text=label) for label, _ in GOAL_OPTIONS[index:index + 2]]
            for index in range(0, len(GOAL_OPTIONS), 2)
        )
        rows.append([KeyboardButton(text=CUSTOM_GOAL_BUTTON)])
    if step in {"experience", "goal", "language_custom"}:
        rows.append([KeyboardButton(text=BACK_BUTTON)])
    rows.append([KeyboardButton(text=CANCEL_BUTTON)])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        input_field_placeholder="گزینه‌ای انتخاب کن یا پاسخت را بنویس",
    )


def experience_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="تازه‌کار", callback_data="onboarding:experience:junior"),
                InlineKeyboardButton(text="متوسط", callback_data="onboarding:experience:mid"),
                InlineKeyboardButton(text="پیشرفته", callback_data="onboarding:experience:senior"),
            ],
            [
                InlineKeyboardButton(text="بازگشت", callback_data="onboarding:back"),
                InlineKeyboardButton(text="لغو عملیات", callback_data="onboarding:cancel"),
            ],
        ]
    )


def language_confirmation_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="بله، زبان برنامه‌نویسی است", callback_data="onboarding:language:confirm")],
            [
                InlineKeyboardButton(text="بازگشت", callback_data="onboarding:language:back"),
                InlineKeyboardButton(text="لغو عملیات", callback_data="onboarding:cancel"),
            ],
        ]
    )


def goal_clarification_keyboard() -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=label) for label, _ in INCOME_CLARIFICATIONS[index:index + 2]]
        for index in range(0, len(INCOME_CLARIFICATIONS), 2)
    ]
    rows.extend([[KeyboardButton(text=BACK_BUTTON)], [KeyboardButton(text=CANCEL_BUTTON)]])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, input_field_placeholder="یک مسیر را انتخاب کن")


def goal_retry_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 تلاش دوباره", callback_data="onboarding:goal:retry")],
            [InlineKeyboardButton(text="لغو عملیات", callback_data="onboarding:cancel")],
        ]
    )


def submission_keyboard() -> ReplyKeyboardMarkup:
    return cancel_keyboard("کد یا فایل راه‌حل را بفرست")


def cancel_keyboard(placeholder: str = "برای لغو، دکمه را بزن") -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=CANCEL_BUTTON)]],
        resize_keyboard=True,
        input_field_placeholder=placeholder,
    )


def challenge_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💡 راهنمایی ۱ از ۳", callback_data="challenge:hint:1"),
                InlineKeyboardButton(text="📨 ارسال راه‌حل", callback_data="nav:submit"),
            ],
            [
                InlineKeyboardButton(text="📈 پیشرفت من", callback_data="nav:progress"),
                InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="nav:menu"),
            ],
        ]
    )


def retry_keyboard(callback_data: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 تلاش دوباره", callback_data=callback_data)],
            [InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="nav:menu")],
        ]
    )


def profile_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ ویرایش پروفایل", callback_data="profile:edit")]
        ]
    )


def roadmap_setup_keyboard(template, selected_skill_keys: set[str]) -> InlineKeyboardMarkup:
    from bot.roadmap_templates import SKILLS

    rows = []
    buttons = []
    for node in template.nodes:
        skill = SKILLS[node.skill_key]
        marker = "✅ " if node.skill_key in selected_skill_keys else "▫️ "
        buttons.append(
            InlineKeyboardButton(
                text=(marker + skill.name)[:60],
                callback_data=f"roadmap:skill:{node.skill_key}",
            )
        )
        if len(buttons) == 2:
            rows.append(buttons)
            buttons = []
    if buttons:
        rows.append(buttons)
    rows.extend(
        [
            [InlineKeyboardButton(text="✅ تأیید مهارت‌ها و ساخت مسیر", callback_data="roadmap:generate")],
            [InlineKeyboardButton(text="لغو", callback_data="roadmap:cancel_setup")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def roadmap_overview_keyboard(roadmap_id: int, nodes, offset: int = 0, page_size: int = 5) -> InlineKeyboardMarkup:
    status_icons = {"locked": "🔒", "available": "◯", "in_progress": "▶", "completed": "✓"}
    rows = [
        [InlineKeyboardButton(
            text=f"{status_icons.get(node.status, '•')} {node.title}"[:60],
            callback_data=f"roadmap:node:{roadmap_id}:{node.pk}",
        )]
        for node in nodes[offset:offset + page_size]
    ]
    navigation = []
    if offset > 0:
        navigation.append(InlineKeyboardButton(text="‹ قبلی", callback_data=f"roadmap:page:{roadmap_id}:{max(0, offset - page_size)}"))
    if offset + page_size < len(nodes):
        navigation.append(InlineKeyboardButton(text="بعدی ›", callback_data=f"roadmap:page:{roadmap_id}:{offset + page_size}"))
    if navigation:
        rows.append(navigation)
    rows.append([InlineKeyboardButton(text="🔄 به‌روزرسانی مسیر", callback_data=f"roadmap:update:{roadmap_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def roadmap_node_keyboard(roadmap_id: int, node) -> InlineKeyboardMarkup:
    rows = []
    if node.status == "available":
        rows.append([InlineKeyboardButton(text="شروع این مرحله", callback_data=f"roadmap:start:{roadmap_id}:{node.pk}")])
    elif node.status == "in_progress":
        rows.append([InlineKeyboardButton(text="تکمیل این مرحله", callback_data=f"roadmap:complete:{roadmap_id}:{node.pk}")])
    rows.append([InlineKeyboardButton(text="بازگشت به مسیر", callback_data=f"roadmap:overview:{roadmap_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def roadmap_update_confirmation_keyboard(roadmap_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="بله، مهارت‌ها را مرور می‌کنم", callback_data=f"roadmap:confirm_update:{roadmap_id}")],
            [InlineKeyboardButton(text="انصراف", callback_data=f"roadmap:overview:{roadmap_id}")],
        ]
    )

 
def hint_stage_keyboard(level: int) -> InlineKeyboardMarkup:
    if level == 1:
        label, callback = "راهنمایی دقیق‌تر (۲ از ۳)", "challenge:hint:2"
    elif level == 2:
        label, callback = "راهنمایی نهایی (۳ از ۳)", "challenge:hint:3"
    else:
        return InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="nav:menu")]]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=callback)],
            [InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="nav:menu")],
        ]
    )

 
def skill_assessment_keyboard(session_key: str, question: dict) -> InlineKeyboardMarkup:
    rows = []
    options = question.get("options", {})
    index = question.get("index")
    for key in ("a", "b", "c", "d"):
        if key in options:
            rows.append([
                InlineKeyboardButton(
                    text=f"{key.upper()}) {options[key]}"[:60],
                    callback_data=f"assess:{session_key}:{index}:{key}",
                )
            ])
    rows.append([
        InlineKeyboardButton(text="لغو آزمون", callback_data=f"assess:cancel:{session_key}")
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)



def skill_review_keyboard(session_key: str, question: dict) -> InlineKeyboardMarkup:
    rows = []
    options = question.get("options", {})
    index = question.get("index")
    for key in ("a", "b", "c", "d"):
        if key in options:
            rows.append([
                InlineKeyboardButton(
                    text=f"{key.upper()}) {options[key]}"[:60],
                    callback_data=f"skillreview:{session_key}:{index}:{key}",
                )
            ])
    rows.append([
        InlineKeyboardButton(text="پایان مرور", callback_data=f"skillreview:cancel:{session_key}")
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_catalog_keyboard(templates, projects=()) -> InlineKeyboardMarkup:
    rows = []
    for project in projects[:5]:
        marker = "✅" if project.status == "completed" else "▶"
        rows.append([
            InlineKeyboardButton(
                text=f"{marker} {project.title}"[:60],
                callback_data=f"pbl:project:{project.pk}",
            )
        ])
    for template in templates:
        rows.append([
            InlineKeyboardButton(
                text=f"🧩 {template.title}"[:60],
                callback_data=f"pbl:template:{template.key}",
            )
        ])
    rows.append([InlineKeyboardButton(text="📂 پروژه‌های من", callback_data="pbl:history:0")])
    rows.append([InlineKeyboardButton(text="🏠 منوی اصلی", callback_data="nav:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_template_keyboard(template_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 شروع این پروژه", callback_data=f"pbl:start:{template_key}")],
            [InlineKeyboardButton(text="‹ بازگشت به فهرست", callback_data="pbl:catalog")],
        ]
    )


def project_overview_keyboard(project) -> InlineKeyboardMarkup:
    icons = {"pending": "▫️", "in_progress": "▶", "completed": "✅"}
    rows = []
    previous_steps_completed = True
    for item in project.milestones.all():
        icon = icons.get(item.status, "•")
        if item.status != "completed" and not previous_steps_completed:
            icon = "🔒"
        rows.append([
            InlineKeyboardButton(
                text=f"{icon} {item.title}"[:60],
                callback_data=f"pbl:milestone:{project.pk}:{item.pk}",
            )
        ])
        if item.status != "completed":
            previous_steps_completed = False
    rows.append([InlineKeyboardButton(text="‹ پروژه‌های من", callback_data="pbl:history:0")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_milestone_keyboard(
    project_id: int,
    milestone,
    *,
    can_start: bool = False,
) -> InlineKeyboardMarkup:
    rows = []
    if milestone.status == "pending" and can_start:
        rows.append([
            InlineKeyboardButton(
                text="▶ شروع این مرحله",
                callback_data=f"pbl:start_milestone:{project_id}:{milestone.pk}",
            )
        ])
    elif milestone.status == "in_progress":
        rows.append([
            InlineKeyboardButton(
                text="📨 ثبت خروجی و تکمیل مرحله",
                callback_data=f"pbl:submit_milestone:{project_id}:{milestone.pk}",
            )
        ])
    elif milestone.status == "completed":
        rows.append([
            InlineKeyboardButton(
                text="✏️ ویرایش مدرک ثبت‌شده",
                callback_data=f"pbl:edit_evidence:{project_id}:{milestone.pk}",
            )
        ])
    rows.append([
        InlineKeyboardButton(
            text="‹ بازگشت به پروژه",
            callback_data=f"pbl:project:{project_id}",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def project_evidence_type_keyboard(
    project_id: int,
    milestone_id: int,
    *,
    editing: bool = False,
) -> InlineKeyboardMarkup:
    prefix = "pbl:ed" if editing else "pbl:ev"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔗 لینک مخزن یا Commit", callback_data=f"{prefix}:{project_id}:{milestone_id}:r")],
            [InlineKeyboardButton(text="🌐 لینک نسخهٔ نمایشی", callback_data=f"{prefix}:{project_id}:{milestone_id}:d")],
            [InlineKeyboardButton(text="📝 توضیح، کد یا نتیجهٔ تست", callback_data=f"{prefix}:{project_id}:{milestone_id}:t")],
            [InlineKeyboardButton(text="انصراف", callback_data="pbl:evidence_cancel")],
        ]
    )



def project_history_keyboard(
    projects,
    *,
    offset: int,
    total_count: int,
    page_size: int = 5,
) -> InlineKeyboardMarkup:
    rows = []
    for project in projects:
        marker = "✅" if project.status == "completed" else "▶"
        rows.append([
            InlineKeyboardButton(
                text=f"{marker} {project.title}"[:60],
                callback_data=f"pbl:project:{project.pk}",
            )
        ])

    navigation = []
    if offset > 0:
        navigation.append(
            InlineKeyboardButton(
                text="‹ قبلی",
                callback_data=f"pbl:history:{max(0, offset - page_size)}",
            )
        )
    if offset + len(projects) < total_count:
        navigation.append(
            InlineKeyboardButton(
                text="بعدی ›",
                callback_data=f"pbl:history:{offset + page_size}",
            )
        )
    if navigation:
        rows.append(navigation)
    rows.append([InlineKeyboardButton(text="‹ فهرست پروژه‌های جدید", callback_data="pbl:catalog")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
