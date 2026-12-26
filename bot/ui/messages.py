import html
import math
from collections.abc import Iterable, Mapping
from typing import Any

from django.utils import timezone

from bot.onboarding_data import INCOME_CLARIFICATIONS
from bot.skill_assessment_bank import SKILL_KEYS
from bot.skill_taxonomy import SKILL_CATALOG

MAX_MESSAGE_LENGTH = 4096


def escape_html(value: Any, limit: int = 1000) -> str:
    text = "" if value is None else str(value)
    parts = []
    output_length = 0
    truncated = False
    for character in text:
        escaped = html.escape(character, quote=False)
        if output_length + len(escaped) > limit:
            truncated = True
            break
        parts.append(escaped)
        output_length += len(escaped)
    if truncated and output_length < limit:
        parts.append("…")
    return "".join(parts)


def format_challenge(challenge: Mapping[str, Any], user: Any) -> str:
    experience = {
        "junior": "تازه‌کار",
        "mid": "متوسط",
        "senior": "پیشرفته",
    }.get(getattr(user, "experience_level", None), "ثبت‌نشده")
    difficulty = {
        "easy": "آسان",
        "medium": "متوسط",
        "hard": "دشوار",
    }.get(challenge.get("difficulty"), "متوسط")
    language = getattr(user, "primary_language", None) or "ثبت‌نشده"
    hint = challenge.get("hint")
    hint_status = "برای دریافت راهنمایی مرحله‌ای، دکمهٔ «راهنمایی» را بزن." if hint else "برای این تمرین راهنمای جداگانه‌ای در نظر گرفته نشده است."
    roadmap_node = challenge.get("roadmap_node")
    roadmap_line = ""
    if isinstance(roadmap_node, Mapping):
        roadmap_line = f"\nمرحلهٔ مسیر: {escape_html(roadmap_node.get('title') or 'مرحلهٔ یادگیری', 180)}\n"
    return (
        "<b>🎯 چالش روز</b>\n\n"
        f"<b>{escape_html(challenge.get('title') or 'چالش برنامه‌نویسی', 300)}</b>\n\n"
        f"{escape_html(challenge.get('description') or 'توضیحی برای این چالش ثبت نشده است.', 2500)}\n\n"
        f"تجربه: {escape_html(experience, 60)}  |  سختی چالش: {escape_html(difficulty, 60)}\n"
        f"زبان: {escape_html(language, 100)}{roadmap_line}\n"
        f"{hint_status}\n"
        "وقتی آماده بودی، راه‌حلت را با دکمهٔ «ارسال راه‌حل» بفرست تا بررسی‌اش کنیم."
    )


def format_profile(user: Any) -> str:
    adaptive_difficulty = {
        "easy": "آسان",
        "medium": "متوسط",
        "hard": "دشوار",
    }.get(getattr(user, "adaptive_difficulty", "medium"), "متوسط")
    experience = {
        "junior": "تازه‌کار",
        "mid": "متوسط",
        "senior": "پیشرفته",
    }.get(getattr(user, "experience_level", None), "ثبت‌نشده")
    username = getattr(user, "username", None)
    return (
        "<b>👤 پروفایل من</b>\n\n"
        f"زبان برنامه‌نویسی: {escape_html(getattr(user, 'primary_language', None) or 'ثبت‌نشده', 200)}\n"
        f"سطح تجربه: {experience}\n"
        f"سطح چالش‌ها: {adaptive_difficulty}\n"
        f"هدف یادگیری: {escape_html(getattr(user, 'goal', None) or 'هنوز مشخص نشده', 600)}\n"
        f"نام کاربری: {escape_html('@' + username if username else 'ثبت نشده', 200)}"
    )


def format_onboarding_prompt(step: str, *, custom: bool = False, clarification: bool | str = False) -> str:
    step_number = "۱" if step in {"language", "language_custom"} else "۲" if step == "experience" else "۳"
    heading = f"<b>تنظیم پروفایل</b>\n\n<b>گام {step_number} از ۳</b>\n\n"
    if step in {"language", "language_custom"}:
        if custom:
            body = "نام زبان برنامه‌نویسی را بنویس؛ مثلاً Rust، Julia یا Elixir."
        else:
            body = "زبان اصلی برنامه‌نویسی‌ات را انتخاب کن. اگر گزینه‌اش را نمی‌بینی، «زبان دیگر» را بزن و نامش را بنویس."
        return heading + f"<b>زبان برنامه‌نویسی</b>\n{body}"
    if step == "experience":
        return (
            heading
            + "<b>سطح تجربه‌ات را انتخاب کن:</b>\n\n"
            + "<b>Junior — تازه‌کار</b>\nدر حال یادگیری مبانی و ساخت برنامه‌های ساده.\n\n"
            + "<b>Mid — متوسط</b>\nمی‌توانی مستقل برنامه بسازی و با ابزارهای رایج کار کنی.\n\n"
            + "<b>Senior — پیشرفته</b>\nدر طراحی سیستم‌ها و حل مسائل پیچیده تجربه داری."
        )
    if clarification:
        choices = "، ".join(label for label, _ in INCOME_CLARIFICATIONS)
        question = (
            "برای کسب درآمد از برنامه‌نویسی، بیشتر به کدام مسیر علاقه داری؟\n"
            if clarification == "income"
            else "برای دقیق‌تر شدن هدفت، دوست داری روی کدام مسیر کار کنی؟\n"
        )
        return (
            heading
            + question
            + f"یکی از این گزینه‌ها را انتخاب کن یا مسیر دلخواهت را بنویس: {escape_html(choices, 200)}."
        )
    if custom:
        return heading + "<b>هدف یادگیری</b>\nمی‌خواهی با یادگیری برنامه‌نویسی به چه چیزی برسی؟ هرچقدر لازم است توضیح بده."
    return heading + "<b>هدف یادگیری</b>\nیکی از هدف‌ها را انتخاب کن؛ اگر گزینهٔ مناسب خودت را نمی‌بینی، «هدف شخصی» را بزن."


def format_language_confirmation(language: str) -> str:
    return (
        "<b>زبان در فهرست نیست</b>\n\n"
        f"آیا «{escape_html(language, 100)}» نام یک زبان برنامه‌نویسی است؟\n"
        "اگر نام درست است، آن را تأیید کن تا در پروفایلت ذخیره شود."
    )


def format_attempts(attempts: Iterable[Mapping[str, Any]], streak: int) -> str:
    rows = []
    for attempt in attempts:
        date = attempt.get("date")
        date_text = date.isoformat() if hasattr(date, "isoformat") else str(date or "—")
        date_text = _persian_digits(date_text)
        challenge = attempt.get("challenge_key") or "چالش روزانه"
        rows.append(f"• {escape_html(date_text, 40)} — {escape_html(challenge, 240)}")
    if not rows:
        return "<b>📈 پیشرفت من</b>\n\nهنوز تمرینی ثبت نکرده‌ای. از بخش «چالش روز» اولین تمرینت را شروع کن؛ بعد از ارسال راه‌حل، سابقه‌ات اینجا نمایش داده می‌شود."
    return (
        "<b>📈 پیشرفت من</b>\n\n"
        f"تلاش‌های اخیر:\n{chr(10).join(rows[:10])}\n\n"
        f"🔥 روزهای پیاپی تمرین: {_persian_digits(max(0, streak))}"
    )


def format_submission_feedback(
    feedback: Any,
    streak: int,
    used_local: bool,
    verification_score: float | None = None,
    verification_reason: str | None = None,
) -> str:
    try:
        score = max(0.0, min(1.0, float(feedback.score or 0.0))) * 10
    except (AttributeError, TypeError, ValueError):
        score = 0.0
    sections = [
        "<b>✅ راه‌حل با موفقیت ثبت شد</b>",
        f"🎯 امتیاز راه‌حل: {_persian_digits(f'{score:.1f}')}/۱۰",
        f"🔥 روزهای پیاپی تمرین: {_persian_digits(max(1, streak))}",
    ]
    if verification_score is not None:
        sections.append(f"میزان تطبیق با خواستهٔ تمرین: {_persian_digits(f'{max(0.0, min(1.0, verification_score)) * 100:.0f}')}٪")
    if verification_reason:
        sections.append(f"توضیح ارزیابی:\n{escape_html(verification_reason, 500)}")
    for title, attribute in (
        ("نقاط قوت", "strengths"),
        ("موارد قابل بهبود", "weaknesses"),
        ("پیشنهاد بعدی", "suggestions"),
    ):
        value = getattr(feedback, attribute, None) or "—"
        sections.append(f"<b>{title}</b>\n{escape_html(value, 700)}")
    if used_local:
        sections.append("<i>سرویس هوش مصنوعی در دسترس نبود؛ این بازخورد با بررسی‌های پایه تولید شده و ممکن است جزئیات کمتری داشته باشد.</i>")
    return "\n\n".join(sections)


def format_result(title: str, body: str, limit: int = 3600) -> str:
    return f"<b>{escape_html(title, 200)}</b>\n\n{escape_html(body, limit)}"


def format_roadmap_setup(template, selected_skill_keys: set[str]) -> str:
    from bot.roadmap_templates import SKILLS

    selected = [SKILLS[key].name for key in selected_skill_keys if key in SKILLS]
    known = ", ".join(escape_html(name, 100) for name in selected) or "هیچ مهارتی انتخاب نشده"
    return (
        "<b>🧭 ساخت مسیر یادگیری</b>\n\n"
        f"هدف: {escape_html(template.target_role, 200)}\n"
        "مهارت‌هایی را که از قبل بلدی انتخاب کن. برای تأیید یک مهارت، پیش‌نیازهایش را هم انتخاب کن.\n"
        "فقط انتخاب‌های تأییدشدهٔ خودت به‌عنوان پیشرفت ثبت می‌شوند.\n\n"
        f"انتخاب‌شده: {known}"
    )


def format_roadmap_overview(roadmap, nodes) -> str:
    nodes = list(nodes)
    total = len(nodes)
    completed = sum(node.status == "completed" for node in nodes)
    percentage = round(completed * 100 / total) if total else 0
    current = next((node for node in nodes if node.status == "in_progress"), None)
    next_node = next((node for node in nodes if node.status == "available"), None)
    remaining = max(0, total - completed)
    current_text = escape_html(current.title, 180) if current else "هنوز مرحله‌ای شروع نشده"
    next_text = escape_html(next_node.title, 180) if next_node else "مرحلهٔ تازه‌ای باز نیست"
    return (
        "<b>🧭 مسیر یادگیری</b>\n\n"
        f"هدف: {escape_html(roadmap.target_role, 300)}\n"
        f"پیشرفت: {_persian_digits(percentage)}٪ ({_persian_digits(completed)} از {_persian_digits(total)} مرحله)\n"
        f"مرحلهٔ فعلی: {current_text}\n"
        f"مرحلهٔ بعدی: {next_text}\n"
        f"مرحله‌های باقی‌مانده: {_persian_digits(remaining)}\n\n"
        "برای جزئیات، یکی از مرحله‌های فهرست را انتخاب کن."
    )


def format_roadmap_node(node) -> str:
    status_labels = {
        "locked": "قفل‌شده",
        "available": "آمادهٔ شروع",
        "in_progress": "در حال یادگیری",
        "completed": "تکمیل‌شده",
    }
    skill_name = getattr(getattr(node, "skill", None), "name", None) or node.title
    prerequisites = list(node.prerequisites.all())
    prerequisite_text = ", ".join(escape_html(item.title, 120) for item in prerequisites) or "ندارد"
    objectives = node.objectives or []
    objective_text = "\n".join(f"• {escape_html(item, 300)}" for item in objectives[:4]) or "برای این مرحله هدفی ثبت نشده است."
    difficulty = {"easy": "آسان", "medium": "متوسط", "hard": "دشوار"}.get(node.difficulty, "متوسط")
    return (
        f"<b>{escape_html(skill_name, 200)}</b>\n\n"
        f"{escape_html(node.description, 1000)}\n\n"
        f"<b>هدف‌های یادگیری</b>\n{objective_text}\n\n"
        f"پیش‌نیازها: {prerequisite_text}\n"
        f"سختی پیشنهادی: {difficulty}\n"
        f"وضعیت: {status_labels.get(node.status, 'نامشخص')}"
    )


def format_skill_progress(progress_items) -> str:
    if not progress_items:
        return (
            "<b>📊 مهارت‌ها و نقاط ضعف</b>\n\n"
            "هنوز ارزیابی مهارتی ثبت نشده است. پس از بررسی چند راه‌حل، "
            "نقاط قوت و زمینه‌های نیازمند تمرین اینجا نمایش داده می‌شوند."
        )
    trend_labels = {
        "improving": "در حال بهبود",
        "stable": "ثابت",
        "declining": "نیازمند توجه",
    }
    rows = []
    for item in progress_items[:20]:
        name = escape_html(item.skill.name, 100)
        mastery = max(0, min(100, round(float(item.mastery_score) * 100)))
        weakness = max(0, min(100, round(float(item.weakness_score) * 100)))
        trend = trend_labels.get(item.trend, "ثابت")
        next_review = getattr(item, "next_review_at", None)
        skill_key = getattr(item.skill, "key", None)
        if next_review is None and skill_key in SKILL_KEYS:
            review_label = "زمان مرور: هنوز تنظیم نشده"
        elif next_review is None:
            review_label = "مرور فاصله‌دار: فعلاً برای این مهارت در دسترس نیست"
        elif next_review <= timezone.now():
            review_label = "مرور: سررسید شده"
        else:
            days_remaining = max(1, math.ceil((next_review - timezone.now()).total_seconds() / 86400))
            review_label = f"مرور بعدی: حدود {_persian_digits(days_remaining)} روز دیگر"
        rows.append(
            f"<b>{name}</b>\n"
            f"تسلط تخمینی: {_persian_digits(mastery)}٪  |  نیاز به تمرین: {_persian_digits(weakness)}٪\n"
            f"روند: {trend}  |  تعداد بررسی‌ها: {_persian_digits(item.assessment_count)}\n"
            f"{review_label}"
        )
    return "<b>📊 مهارت‌ها و نقاط ضعف</b>\n\n" + "\n\n".join(rows)


def format_standalone_code_review(report: Mapping[str, Any]) -> str:
    """Render a bounded, HTML-safe standalone code review."""
    score = report.get("score", 0.0)
    try:
        score_text = f"{_persian_digits(f'{max(0.0, min(1.0, float(score))) * 10:.1f}')}/۱۰"
    except (TypeError, ValueError):
        score_text = "—"

    source = "تحلیل هوش مصنوعی" if report.get("source") == "ai" else "بررسی پایه"
    sections = [
        "<b>🧪 گزارش بررسی کد</b>",
        f"امتیاز کیفیت: <b>{score_text}</b>  |  منبع: {source}",
        escape_html(report.get("summary") or "گزارش خلاصه‌ای تولید نشد.", 300),
    ]
    strengths = report.get("strengths") or []
    if strengths:
        sections.append("<b>نقاط قوت</b>\n" + "\n".join(
            f"• {escape_html(item, 140)}" for item in strengths[:3]
        ))

    findings = report.get("findings") or []
    if findings:
        severity_labels = {"critical": "بحرانی", "high": "زیاد", "medium": "متوسط", "low": "کم"}
        rows = []
        for finding in findings[:4]:
            if not isinstance(finding, Mapping):
                continue
            severity = severity_labels.get(finding.get("severity"), "نامشخص")
            category_labels = {
                "security": "امنیت",
                "performance": "کارایی",
                "correctness": "درستی",
                "readability": "خوانایی",
                "maintainability": "نگهداشت‌پذیری",
                "testing": "آزمون",
                "style": "سبک کدنویسی",
                "general": "عمومی",
            }
            raw_category = finding.get("category") or "general"
            normalized_category = (
                category_labels.get(raw_category, raw_category)
                if isinstance(raw_category, str)
                else raw_category
            )
            category = escape_html(normalized_category, 50)
            line = finding.get("line")
            line_text = f" — خط {_persian_digits(line)}" if isinstance(line, int) and not isinstance(line, bool) else ""
            evidence = escape_html(finding.get("evidence") or "شواهد کافی ارائه نشده است.", 180)
            recommendation = escape_html(finding.get("recommendation") or "این بخش را بازبینی کن.", 180)
            rows.append(
                f"• <b>{severity} / {category}{line_text}</b>\n"
                f"  مشاهده: {evidence}\n  پیشنهاد: {recommendation}"
            )
        if rows:
            sections.append("<b>موارد قابل بررسی</b>\n" + "\n".join(rows))

    complexity = report.get("complexity") or {}
    time_value = escape_html(complexity.get("time") or "قابل تعیین نیست", 100)
    space_value = escape_html(complexity.get("space") or "قابل تعیین نیست", 100)
    sections.append(f"<b>پیچیدگی تخمینی</b>\nزمان: {time_value}\nحافظه: {space_value}")

    next_steps = report.get("next_steps") or []
    if next_steps:
        sections.append("<b>قدم‌های بعدی</b>\n" + "\n".join(
            f"• {escape_html(item, 120)}" for item in next_steps[:2]
        ))
    if report.get("truncated"):
        sections.append("<i>به دلیل محدودیت اندازه، فقط ۱۲٬۰۰۰ نویسهٔ ابتدایی کد به مدل هوش مصنوعی ارسال شد.</i>")
    if report.get("source") != "ai":
        sections.append("<i>سرویس هوش مصنوعی پاسخ کامل نداد؛ این گزارش بر پایهٔ بررسی‌های پایه تهیه شده و جایگزین بازبینی کامل امنیتی یا اجرای تست‌ها نیست.</i>")

    rendered = "\n\n".join(sections)
    if len(rendered) > MAX_MESSAGE_LENGTH - 100:
        # Keep valid HTML by dropping optional tail sections instead of cutting markup.
        while len(rendered) > MAX_MESSAGE_LENGTH - 100 and len(sections) > 3:
            sections.pop()
            rendered = "\n\n".join(sections)
    return rendered

 

def _persian_digits(value: Any) -> str:
    return str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def format_skill_assessment_question(question: Mapping[str, Any]) -> str:
    prompt = escape_html(question.get("prompt") or "پرسش ارزیابی", 700)
    skill = escape_html(question.get("skill_name") or "مهارت", 100)
    index = question.get("index", 0)
    total = question.get("total", 12)
    current_label = _persian_digits(int(index) + 1)
    total_label = _persian_digits(int(total))
    difficulty_labels = {"easy": "آسان", "medium": "متوسط", "hard": "پیشرفته"}
    difficulty = difficulty_labels.get(question.get("difficulty"), "متوسط")
    return (
        f"<b>پرسش {current_label} از {total_label}</b>\n"
        f"مهارت: {skill}  |  سطح سؤال: {difficulty}\n\n{prompt}"
    )


def format_skill_assessment_result(summary: Mapping[str, Any]) -> str:
    total = max(0, min(40, int(summary.get("total", 0))))
    correct = max(0, min(total, int(summary.get("correct", 0))))
    level_labels = {
        "strong": "تسلط خوب",
        "developing": "در حال یادگیری",
        "needs_practice": "نیازمند تمرین",
    }
    rows = []
    for item in summary.get("skills", [])[:6]:
        if not isinstance(item, Mapping):
            continue
        name = escape_html(item.get("name") or item.get("skill") or "مهارت", 120)
        recommendation = escape_html(item.get("recommendation") or "", 170)
        explanation = escape_html(item.get("explanation") or "", 220)
        level = level_labels.get(item.get("level"), "نیازمند تمرین")
        skill_correct = max(0, min(2, int(item.get("correct_count", 0))))
        difficulty = escape_html(item.get("highest_difficulty_label") or "—", 40)
        detail = f"\nتوضیح: {explanation}" if explanation else ""
        rows.append(
            f"<b>{name}</b> — {level} ({_persian_digits(skill_correct)}/۲)\n"
            f"بالاترین سطح: {difficulty}\n{recommendation}{detail}"
        )
    details = "\n\n".join(rows) if rows else "جزئیات مهارت در دسترس نیست."
    return (
        "<b>✅ سنجش هوشمند مهارت کامل شد</b>\n\n"
        f"پاسخ درست: <b>{_persian_digits(correct)} از {_persian_digits(total)}</b>\n\n"
        f"{details}\n\n"
        "<i>ترتیب مهارت‌ها با توجه به سابقهٔ ضعف‌ها تنظیم شد و سطح سؤال دوم بر اساس پاسخ اول تغییر کرد. "
        "این نتیجه یک تخمین آموزشی است، نه گواهی یا ارزیابی جامع.</i>"
    )



def format_skill_review_question(question: Mapping[str, Any]) -> str:
    prompt = escape_html(question.get("prompt") or "پرسش مرور", 700)
    skill = escape_html(question.get("skill_name") or "مهارت", 100)
    index = _persian_digits(int(question.get("index", 0)) + 1)
    total = _persian_digits(question.get("total", 1))
    difficulty_labels = {"easy": "آسان", "medium": "متوسط", "hard": "پیشرفته"}
    difficulty = difficulty_labels.get(question.get("difficulty"), "متوسط")
    return (
        f"<b>🔁 مرور فاصله‌دار {index} از {total}</b>\n"
        f"مهارت: {skill}  |  سطح سؤال: {difficulty}\n\n{prompt}\n\n"
        "<i>پیش از دیدن پاسخ قبلی، خودت تلاش کن. نتیجه مشخص می‌کند این مهارت را چه زمانی دوباره مرور کنیم.</i>"
    )


def format_skill_review_result(summary: Mapping[str, Any]) -> str:
    total = max(0, min(len(SKILL_KEYS), int(summary.get("total", 0))))
    correct = max(0, min(total, int(summary.get("correct", 0))))
    rows = []
    for item in summary.get("reviews", [])[:len(SKILL_KEYS)]:
        if not isinstance(item, Mapping):
            continue
        key = item.get("skill_key", "مهارت")
        skill = SKILL_CATALOG.get(key) if isinstance(key, str) else None
        name = escape_html(skill.name if skill else str(key).replace("_", " "), 100)
        status = "پاسخ درست" if item.get("correct") is True else "نیازمند مرور دوباره"
        interval = max(1, min(365, int(item.get("interval_days", 1))))
        detail = ""
        if item.get("correct") is not True:
            correct_option = escape_html(item.get("correct_option") or "پاسخ در دسترس نیست", 180)
            explanation = escape_html(item.get("explanation") or "", 220)
            detail = f"\nپاسخ درست: {correct_option}"
            if explanation:
                detail += f"\nتوضیح: {explanation}"
        rows.append(
            f"<b>{name}</b> — {status}\n"
            f"مرور بعدی: {_persian_digits(interval)} روز دیگر{detail}"
        )
    details = "\n\n".join(rows) if rows else "جزئیات مرور در دسترس نیست."
    return (
        "<b>✅ مرور مهارت‌ها تمام شد</b>\n\n"
        f"پاسخ درست: <b>{_persian_digits(correct)} از {_persian_digits(total)}</b>\n\n"
        f"{details}\n\n"
        "<i>پاسخ اشتباه فاصله را به یک روز برمی‌گرداند؛ پاسخ‌های درست به‌تدریج فاصلهٔ بیشتری می‌گیرند.</i>"
    )


def format_project_catalog(templates, active_projects=()) -> str:
    template_rows = [
        f"• <b>{escape_html(item.title, 150)}</b> — حدود {_persian_digits(item.estimated_hours)} ساعت"
        for item in templates
    ]
    active_rows = [
        f"• {escape_html(item.title, 150)}"
        for item in active_projects[:5]
    ]
    sections = ["<b>🧱 یادگیری مبتنی بر پروژه</b>"]
    if active_rows:
        sections.append("<b>پروژه‌های فعال تو</b>\n" + "\n".join(active_rows))
    sections.append(
        "<b>قالب‌های آماده</b>\n"
        + ("\n".join(template_rows) if template_rows else "فعلاً قالبی برای زبان ثبت‌شده در پروفایلت وجود ندارد.")
    )
    sections.append(
        "یک پروژه را انتخاب کن و مرحله‌ها را به‌ترتیب پیش ببر. برای هر مرحله، نوع مدرک پیشنهادی و "
        "معیارهای پذیرش را می‌بینی. می‌توانی لینک مخزن، لینک نسخهٔ نمایشی یا توضیح و نتیجهٔ تست را ثبت کنی. "
        "ثبت مدرک به‌معنای بررسی خودکار کد یا تأیید قطعی مهارت نیست."
    )
    return "\n\n".join(sections)


def format_project_template(template) -> str:
    level_labels = {
        "junior": "تازه‌کار (Junior)",
        "mid": "متوسط (Mid)",
        "senior": "پیشرفته (Senior)",
    }
    levels = "، ".join(level_labels.get(level, level) for level in template.recommended_levels)
    preview_milestones = template.milestones[:6]
    milestones = "\n".join(
        f"{index}. <b>{escape_html(item.title, 120)}</b>\n"
        f"   خروجی: {escape_html(item.deliverable, 260)}"
        for index, item in enumerate(preview_milestones, start=1)
    )
    remaining = len(template.milestones) - len(preview_milestones)
    if remaining:
        milestones += (
            f"\n... و {_persian_digits(remaining)} مرحلهٔ دیگر را "
            "پس از شروع پروژه می‌توانی ببینی."
        )
    return (
        f"<b>🧩 {escape_html(template.title, 160)}</b>\n\n"
        f"{escape_html(template.description, 750)}\n\n"
        f"زبان: {escape_html(template.language, 60)}\n"
        f"سطح پیشنهادی: {escape_html(levels, 80)}\n"
        f"زمان تخمینی: {_persian_digits(template.estimated_hours)} ساعت\n"
        f"تعداد مرحله‌ها: {_persian_digits(len(template.milestones))}\n\n"
        f"<b>مرحله‌ها</b>\n{milestones}"
    )


def format_user_projects(
    projects,
    *,
    offset: int = 0,
    total_count: int | None = None,
    page_size: int = 5,
) -> str:
    projects = list(projects)
    if not projects:
        return "<b>پروژه‌های من</b>\n\nهنوز پروژه‌ای شروع نکرده‌ای."

    total_count = len(projects) if total_count is None else max(0, total_count)
    page_count = max(1, math.ceil(total_count / page_size))
    page_number = offset // page_size + 1
    rows = []
    for project in projects:
        milestones = list(project.milestones.all())
        completed = sum(item.status == "completed" for item in milestones)
        total = len(milestones)
        percentage = round(completed * 100 / total) if total else 0
        status = "تکمیل‌شده" if project.status == "completed" else "در حال انجام"
        rows.append(
            f"<b>{escape_html(project.title, 160)}</b> — {status}\n"
            f"پیشرفت: {_persian_digits(completed)} از {_persian_digits(total)} مرحله ({_persian_digits(percentage)}٪)"
        )
    heading = "<b>📂 پروژه‌های من</b>"
    if page_count > 1:
        heading += f" — صفحهٔ {_persian_digits(page_number)} از {_persian_digits(page_count)}"
    return heading + "\n\n" + "\n\n".join(rows)


def format_project_overview(project) -> str:
    milestones = list(project.milestones.all())
    total = len(milestones)
    completed = sum(item.status == "completed" for item in milestones)
    percentage = round(completed * 100 / total) if total else 0
    current = next((item for item in milestones if item.status == "in_progress"), None)
    next_item = next((item for item in milestones if item.status == "pending"), None)
    status = "تکمیل‌شده" if project.status == "completed" else "در حال انجام"
    current_text = escape_html(current.title, 140) if current else (
        escape_html(next_item.title, 140) if next_item else "همهٔ مرحله‌ها تکمیل شده‌اند"
    )
    return (
        f"<b>🧱 {escape_html(project.title, 160)}</b>\n\n"
        f"وضعیت: {status}\n"
        f"زبان پیاده‌سازی: {escape_html(project.language, 80)}\n"
        f"پیشرفت: {_persian_digits(completed)} از {_persian_digits(total)} مرحله ({_persian_digits(percentage)}٪)\n"
        f"مرحلهٔ فعلی یا بعدی: {current_text}\n\n"
        "برای دیدن خروجی مورد انتظار و معیارهای پذیرش، یکی از مرحله‌ها را انتخاب کن."
    )


def format_project_evidence_prompt(
    milestone,
    evidence_type: str,
    *,
    is_editing: bool = False,
) -> str:
    guidance = getattr(milestone, "evidence_guidance", "") or (
        "خروجی این مرحله را طوری ثبت کن که بتوانی نشان بدهی چه کاری انجام داده‌ای و چطور آن را بررسی کرده‌ای."
    )
    labels = {
        "repository": "لینک مخزن یا Commit",
        "demo": "لینک نسخهٔ نمایشی",
        "text": "توضیح، کد یا نتیجهٔ تست",
    }
    instructions = {
        "repository": (
            "آدرس کامل HTTPS یک مخزن یا Commit در GitHub، GitLab یا Bitbucket را بفرست. "
            "لینک باید به همان بخشی از پروژه مربوط باشد که این مرحله را پوشش می‌دهد."
        ),
        "demo": (
            "آدرس کامل HTTPS نسخهٔ اجراشده را بفرست تا خروجی قابل مشاهده باشد. "
            "اطلاعات ورود یا لینک‌های خصوصی را ارسال نکن."
        ),
        "text": (
            "در ۲۰ تا ۱۵۰۰ نویسه توضیح بده چه چیزی ساختی، کدام معیارها را پوشش دادی و چطور آن را آزمایش کردی. "
            "می‌توانی بخش مرتبطی از کد یا خلاصهٔ خروجی تست را هم اضافه کنی."
        ),
    }
    heading = "ویرایش مدرک مرحله" if is_editing else "ثبت خروجی مرحله"
    edit_note = "\n\nمدرک جدید جایگزین مدرک قبلی می‌شود؛ وضعیت و تاریخ تکمیل مرحله تغییر نمی‌کند." if is_editing else ""
    return (
        f"<b>{heading}</b>\n"
        f"<b>{escape_html(milestone.title, 160)}</b>\n\n"
        f"<b>چه چیزی لازم است؟</b>\n{escape_html(guidance, 500)}\n\n"
        f"<b>نوع مدرک انتخاب‌شده</b>\n{labels.get(evidence_type, 'توضیح، کد یا نتیجهٔ تست')}\n"
        f"{instructions.get(evidence_type, instructions['text'])}\n\n"
        "اطلاعات محرمانه، رمز عبور، توکن یا کلید API را نفرست. "
        "مدرک در سابقهٔ یادگیری‌ات ذخیره می‌شود و به‌صورت خودکار صحت کد را تأیید نمی‌کند."
        f"{edit_note}\n\nبرای لغو، دکمهٔ «لغو عملیات» را بزن."
    )


def format_project_milestone(project, milestone) -> str:
    status_labels = {
        "pending": "آمادهٔ شروع",
        "in_progress": "در حال انجام",
        "completed": "تکمیل‌شده",
    }
    evidence_type_labels = {
        "text": "توضیح، کد یا نتیجهٔ تست",
        "repository": "لینک مخزن یا Commit",
        "demo": "لینک نسخهٔ نمایشی",
    }
    criteria = milestone.acceptance_criteria if isinstance(milestone.acceptance_criteria, list) else []
    criteria_text = "\n".join(f"• {escape_html(item, 200)}" for item in criteria[:6]) or "برای این مرحله معیار جداگانه‌ای ثبت نشده است."
    guidance = getattr(milestone, "evidence_guidance", "") or (
        "یک لینک یا توضیح روشن بفرست که خروجی این مرحله و نحوهٔ بررسی آن را نشان بدهد."
    )
    evidence = ""
    if milestone.status == "completed" and milestone.evidence:
        evidence_type = evidence_type_labels.get(getattr(milestone, "evidence_type", ""), "مدرک متنی")
        evidence = (
            f"\n\n<b>مدرک ثبت‌شده</b> · {evidence_type}\n"
            f"{escape_html(milestone.evidence, 500)}"
        )
    return (
        f"<b>{escape_html(project.title, 150)}</b>\n"
        f"<b>مرحله: {escape_html(milestone.title, 160)}</b>\n\n"
        f"{escape_html(milestone.description, 700)}\n\n"
        f"<b>خروجی مورد انتظار</b>\n{escape_html(milestone.deliverable, 300)}\n\n"
        f"<b>معیارهای پذیرش</b>\n{criteria_text}\n\n"
        f"<b>مدرک پیشنهادی</b>\n{escape_html(guidance, 500)}\n\n"
        f"وضعیت: {status_labels.get(milestone.status, 'نامشخص')}"
        f"{evidence}"
    )


def format_project_completion(project) -> str:
    milestones = list(project.milestones.all())
    completed = sum(item.status == "completed" for item in milestones)
    return (
        f"<b>🎉 پروژهٔ «{escape_html(project.title, 160)}» تکمیل شد</b>\n\n"
        f"هر {_persian_digits(completed)} مرحله با مدرکی که فرستادی در سابقه ثبت شده است.\n"
        "این ثبت به‌معنای بررسی خودکار کد یا تأیید قطعی مهارت نیست. "
        "برای دیدن سابقه یا انتخاب پروژهٔ بعدی از /projects استفاده کن."
    )



def format_learning_analytics(report: Mapping[str, Any] | None) -> str:
    """Render a compact, HTML-safe learning analytics snapshot for Telegram."""
    if report is None:
        return (
            "<b>📈 گزارش تحلیلی یادگیری</b>\n\n"
            "برای ساخت گزارش، ابتدا با /start پروفایلت را ایجاد یا تکمیل کن."
        )

    def count(section: Mapping[str, Any], key: str) -> int:
        value = section.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int):
            return 0
        return max(0, value)

    def percent(value: Any) -> str:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "—"
        numeric = float(value)
        if not math.isfinite(numeric):
            return "—"
        rendered = f"{numeric:.1f}".rstrip("0").rstrip(".")
        return f"{_persian_digits(rendered)}٪"

    activity = report.get("activity") if isinstance(report.get("activity"), Mapping) else {}
    challenges = report.get("challenges") if isinstance(report.get("challenges"), Mapping) else {}
    submissions = report.get("submissions") if isinstance(report.get("submissions"), Mapping) else {}
    skills = report.get("skills") if isinstance(report.get("skills"), Mapping) else {}
    roadmap = report.get("roadmap") if isinstance(report.get("roadmap"), Mapping) else {}
    projects = report.get("projects") if isinstance(report.get("projects"), Mapping) else {}

    active_7 = min(7, count(activity, "active_days_7"))
    active_30 = min(30, count(activity, "active_days_30"))
    completed_7 = count(challenges, "completed_7")
    completed_30 = count(challenges, "completed_30")
    previous_7 = count(challenges, "completed_previous_7")
    change_7 = challenges.get("change_7", completed_7 - previous_7)
    if isinstance(change_7, bool) or not isinstance(change_7, int):
        change_7 = completed_7 - previous_7

    lines = [
        "<b>📈 گزارش تحلیلی یادگیری</b>",
        "<i>بر پایهٔ فعالیت‌هایی که در بات ثبت شده‌اند</i>",
        "",
        "<b>📅 استمرار فعالیت</b>",
        f"روزهای فعال: {_persian_digits(active_7)} از ۷ روز اخیر و {_persian_digits(active_30)} از ۳۰ روز اخیر",
        "",
        "<b>🎯 تمرین روزانه</b>",
        f"چالش تکمیل‌شده: {_persian_digits(completed_7)} در ۷ روز اخیر و {_persian_digits(completed_30)} در ۳۰ روز اخیر",
        f"مجموع چالش‌های تکمیل‌شده: {_persian_digits(count(challenges, 'lifetime_completed'))}",
    ]
    if change_7 > 0:
        lines.append(f"نسبت به ۷ روز قبل، {_persian_digits(change_7)} چالش بیشتر تکمیل کرده‌ای.")
    elif change_7 < 0:
        lines.append(f"تعداد چالش‌های تکمیل‌شده نسبت به ۷ روز قبل، {_persian_digits(abs(change_7))} مورد کمتر بوده است.")

    lines.extend(["", "<b>📨 ارسال راه‌حل</b>"])
    attempts_7 = count(submissions, "attempts_7")
    attempts_30 = count(submissions, "attempts_30")
    if attempts_30:
        lines.append(
            f"ارسال‌های بررسی‌شده: {_persian_digits(attempts_7)} در ۷ روز اخیر و "
            f"{_persian_digits(attempts_30)} در ۳۰ روز اخیر"
        )
        lines.append(
            f"در ۳۰ روز اخیر پذیرفته‌شده: {_persian_digits(count(submissions, 'accepted_30'))}، "
            f"نیازمند اصلاح: {_persian_digits(count(submissions, 'rejected_30'))}"
        )
        lines.append(f"نرخ پذیرش ارسال‌های ثبت‌شده: {percent(submissions.get('acceptance_rate_30'))}")
    else:
        lines.append("در ۳۰ روز اخیر ارسال بررسی‌شده‌ای برای تحلیل ثبت نشده است.")

    lines.extend(["", "<b>🧠 وضعیت مهارت‌ها</b>"])
    evaluated = count(skills, "evaluated")
    if evaluated:
        lines.append(
            f"برآورد میانگین تسلط: {percent(skills.get('average_mastery_percent'))} "
            f"بر پایهٔ {_persian_digits(evaluated)} مهارت دارای شواهد"
        )
        lines.append(
            f"روند مهارت‌ها: {_persian_digits(count(skills, 'improving'))} رو به بهبود، "
            f"{_persian_digits(count(skills, 'declining'))} نیازمند توجه"
        )
        strongest = skills.get("strongest")
        if isinstance(strongest, Mapping):
            lines.append(
                f"نقطهٔ قوت فعلی: {escape_html(strongest.get('name') or 'نامشخص', 120)} "
                f"({percent(strongest.get('mastery_percent'))})"
            )
        priority = skills.get("priority")
        if isinstance(priority, Mapping):
            trend_labels = {
                "improving": "رو به بهبود",
                "stable": "باثبات",
                "declining": "رو به افت",
            }
            trend = trend_labels.get(priority.get("trend"), "بدون روند مشخص")
            lines.append(
                f"اولویت تمرین: {escape_html(priority.get('name') or 'نامشخص', 120)} "
                f"({percent(priority.get('weakness_percent'))} نیاز به تمرین؛ {trend})"
            )
    else:
        lines.append("هنوز شواهد کافی برای برآورد مهارت‌ها ثبت نشده است؛ می‌توانی /assess را اجرا کنی.")

    due = count(skills, "reviews_due")
    if due:
        lines.append(f"مرور سررسیدشده: {_persian_digits(due)} مهارت — برای شروع /review_skills را بزن.")
    else:
        next_review = skills.get("next_review_at")
        if next_review is not None:
            try:
                due_date = timezone.localtime(next_review).strftime("%Y-%m-%d")
                lines.append(f"مرور بعدی از {_persian_digits(due_date)} سررسید می‌شود.")
            except (TypeError, ValueError):
                lines.append("در حال حاضر مرور سررسیدشده‌ای نداری.")

    lines.extend(["", "<b>🧭 مسیر و پروژه‌های عملی</b>"])
    if roadmap.get("active") is True:
        lines.append(
            f"مسیر فعال «{escape_html(roadmap.get('title') or 'مسیر یادگیری', 130)}»: "
            f"{_persian_digits(count(roadmap, 'completed_nodes'))} از "
            f"{_persian_digits(count(roadmap, 'total_nodes'))} مرحله "
            f"({percent(roadmap.get('completion_percent'))})"
        )
    else:
        lines.append("مسیر یادگیری فعالی ثبت نشده است؛ برای ساخت مسیر /roadmap را باز کن.")

    active_projects = count(projects, "active_count")
    if active_projects:
        lines.append(
            f"پروژه‌های فعال: {_persian_digits(active_projects)}؛ "
            f"{_persian_digits(count(projects, 'milestones_completed'))} از "
            f"{_persian_digits(count(projects, 'milestones_total'))} مرحله تکمیل شده "
            f"({percent(projects.get('completion_percent'))})"
        )
    else:
        lines.append("پروژهٔ عملی فعالی ثبت نشده است؛ از /projects می‌توانی یکی را شروع کنی.")

    insights = []
    if active_7 == 0 and active_30 == 0:
        insights.append("در بازهٔ اخیر فعالیت یادگیری ثبت‌شده‌ای دیده نمی‌شود؛ با یک چالش کوچک دوباره شروع کن.")
    if due:
        insights.append("مرورهای سررسیدشده را انجام بده تا فاصلهٔ تمرین‌هایت حفظ شود.")
    if insights:
        lines.extend(["", "<b>پیشنهاد بعدی</b>", *insights[:2]])

    return "\n".join(lines)
