import json
import math
import re
import logging
from asgiref.sync import sync_to_async
from bot.models import CodeFeedback, DailyChallenge, BotUser, ProcessedSubmissionEvent
from bot.services.gemini_client import call_gemini
from bot.services.ai_code_review_prompt import build_code_review_prompt
from bot.services.ai_limits import prepare_ai_submission_excerpt
from django.utils import timezone

logger = logging.getLogger(__name__)


def _normalize_skill_gaps(raw_gaps):
    from bot.skill_taxonomy import SKILL_CATALOG, normalize_skill_key

    normalized = []
    seen = set()
    if not isinstance(raw_gaps, list):
        return normalized

    for item in raw_gaps[:10]:
        if not isinstance(item, dict):
            continue
        key = normalize_skill_key(item.get("skill"))
        severity = item.get("severity")
        confidence = item.get("confidence")
        evidence = item.get("evidence", "")
        if (
            key is None
            or key not in SKILL_CATALOG
            or key in seen
            or not isinstance(severity, str)
            or severity not in {"low", "medium", "high"}
            or isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not isinstance(evidence, str)
            or not evidence.strip()
        ):
            continue
        try:
            confidence_value = float(confidence)
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(confidence_value) or not 0.55 <= confidence_value <= 1.0:
            continue

        seen.add(key)
        normalized.append({
            "skill": key,
            "severity": severity,
            "confidence": round(confidence_value, 3),
            "evidence": evidence.strip()[:500],
        })
    return normalized



def review_code_locally(code_text: str, user_level: str | None = "junior"):
    """
    Simple deterministic local code review fallback.
    Returns a dict with keys: score (0-1 float), strengths (list), weaknesses (list), suggestions (list)
    """
    lines = code_text.splitlines()
    n_lines = len(lines)
    n_chars = len(code_text)
    n_comments = sum(1 for l in lines if l.strip().startswith("#") or l.strip().startswith("//"))
    n_blank = sum(1 for l in lines if not l.strip())
    n_def = len(re.findall(r"^\s*(def|class)\s+", code_text, re.M))
    has_tests = bool(re.search(r"pytest|unittest|assert ", code_text))
    has_todos = bool(re.search(r"TODO|FIXME", code_text))

    strengths = []
    weaknesses = []
    suggestions = []

    if n_lines <= 5:
        strengths.append("کد مختصر و جمع‌وجور است.")
    elif n_lines <= 200:
        strengths.append("کد اندازهٔ متوسط دارد و قابل مرور است.")
    else:
        weaknesses.append("کد خیلی طولانی است — تقسیم به توابع/ماژول‌ها پیشنهاد می‌شود.")

    if n_def >= 1:
        strengths.append(f"شامل {n_def} تابع/کلاس است.")
    else:
        weaknesses.append("توابع یا کلاس‌های تفکیک‌کنندهٔ منطق کم است — توابع کوچک‌تر توصیه می‌شود.")

    comment_ratio = (n_comments / max(1, n_lines))
    if comment_ratio > 0.05:
        strengths.append("توضیحات و comment مناسب دارد.")
    else:
        weaknesses.append("مبهم بودن بخشی از کد به خاطر نبود توضیحات؛ اضافه کردن docstring/comment پیشنهاد می‌شود.")
        suggestions.append("افزودن توضیحات (docstrings) برای توابع مهم.")

    if has_tests:
        strengths.append("آزمایش‌ها/assert وجود دارد.")
    else:
        weaknesses.append("الزامات تستی پوشش داده نشده‌اند.")
        suggestions.append("نوشتن چند تست واحد برای بخش‌های حیاتی.")

    if has_todos:
        weaknesses.append("شواهد TODO/FIXME در کد وجود دارد.")
        suggestions.append("رفع TODOها یا تبدیل به issue در tracker.")

    score = 0.5
    if weaknesses:
        score -= 0.1 * min(len(weaknesses), 3)
    if strengths:
        score += 0.1 * min(len(strengths), 5)
    score = max(0.0, min(1.0, score))

    return {
        "score": round(score, 2),
        "strengths": strengths,
        "weaknesses": weaknesses,
        "suggestions": suggestions
    }


def _choose_best_model(models: list[str]) -> str | None:
    prefs = ["gemini-3", "gemini-pro", "gemini-2.5-flash", "gemini-2.5-pro", "gemini-flash"]
    for p in prefs:
        for m in models:
            if p in m:
                return m
    return models[0] if models else None


def _extract_model_names_from_text(text: str) -> list[str]:
    models = re.findall(r"models/[^\s,;]+", text)
    if not models:
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("models/") or "gemini" in line:
                cleaned = re.sub(r"[^\w\-/\.]", "", line)
                if cleaned:
                    if cleaned.startswith("models/"):
                        models.append(cleaned)
                    else:
                        models.append("models/" + cleaned)
    seen = set()
    out = []
    for m in models:
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


async def review_code_structured(
    user_id: int,
    challenge_key: str,
    code_text: str,
    user_level: str | None = "junior",
    *,
    telegram_id: int | None = None,
    submission_event_id: int | None = None,
):
    """
    Generate structured feedback via Gemini and save CodeFeedback.
    If Gemini fails to return parsable JSON, fallback to a local reviewer.
    Returns tuple: (feedback_obj, used_local_fallback: bool)
    """
    @sync_to_async
    def _get_challenge_meta():
        if submission_event_id is not None:
            event = (
                ProcessedSubmissionEvent.objects
                .select_related("challenge")
                .filter(pk=submission_event_id, challenge__user_id=user_id)
                .first()
            )
            if event is None:
                raise ValueError("Submission event does not belong to this user.")
            challenge = event.challenge
            if challenge_key and challenge.challenge_key != challenge_key:
                raise ValueError("Submission event challenge does not match the requested challenge.")
        else:
            try:
                challenge = DailyChallenge.objects.filter(
                    user_id=user_id,
                    challenge_key=challenge_key,
                ).order_by("-date").first()
                if not challenge:
                    today = timezone.localdate()
                    challenge = DailyChallenge.objects.filter(user_id=user_id, date=today).first()
            except Exception:
                logger.exception("Could not load challenge metadata for user_id=%s", user_id)
                challenge = None
        return {
            "title": getattr(challenge, "title", "(no title)"),
            "description": getattr(challenge, "description", "(no description)")
        }

    meta = await _get_challenge_meta()
    review_excerpt = prepare_ai_submission_excerpt(code_text)
    prompt = build_code_review_prompt(
        meta["title"],
        meta["description"],
        review_excerpt,
        user_level or "junior",
    )
    raw = await call_gemini(prompt, telegram_id=telegram_id)

    used_local = False
    feedback_data = None

    def _looks_diagnostic(s: str | None) -> bool:
        if not s:
            return False
        s_low = s.lower()
        return ("available models" in s_low) or ("لیست مدل" in s_low) or s.strip().startswith("⚠️") or ("models/" in s_low and "list" in s_low)

    if _looks_diagnostic(raw):
        models = _extract_model_names_from_text(raw)
        logger.info("Gemini returned diagnostic with models: %s", models)
        chosen = _choose_best_model(models) if models else None
        if chosen:
            logger.info("Retrying Gemini with preferred_model=%s", chosen)
            raw2 = await call_gemini(prompt, preferred_model=chosen, telegram_id=telegram_id)
            raw = raw2  
        else:
            logger.warning("No candidate model found in diagnostic.")

    try:
        feedback_data = json.loads(raw)
    except Exception:
        m = re.search(r"(\{(?:.|\s)*\})", (raw or ""), re.M)
        if m:
            try:
                feedback_data = json.loads(m.group(1))
            except Exception:
                feedback_data = None

    def _local_feedback_data():
        local = review_code_locally(code_text, user_level=user_level)
        return {
            "score": local["score"],
            "strengths": local["strengths"],
            "weaknesses": local["weaknesses"],
            "suggestions": local["suggestions"],
            "skill_gaps": [],
        }

    if not isinstance(feedback_data, dict):
        logger.warning("Gemini returned a non-object or invalid response; using local review")
        feedback_data = _local_feedback_data()
        used_local = True

    raw_score = feedback_data.get("score")
    try:
        if isinstance(raw_score, bool):
            raise ValueError("Boolean is not a review score")
        score = float(raw_score)
    except (TypeError, ValueError, OverflowError):
        score = math.nan

    # Accept the documented 0..1 scale and legacy 0..10 / 0..100 scales,
    # but never let NaN, infinity, or out-of-range values become a perfect score.
    if not math.isfinite(score) or score < 0.0 or score > 100.0:
        logger.warning("Gemini returned an invalid review score; using local review")
        feedback_data = _local_feedback_data()
        used_local = True
        score = float(feedback_data["score"])
    elif score > 10.0:
        score /= 100.0
    elif score > 1.0:
        score /= 10.0
    score = max(0.0, min(1.0, score))

    def _to_text_list(v):
        if v is None:
            return []
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
        if isinstance(v, str) and ("\n" in v):
            return [line.strip() for line in v.splitlines() if line.strip()]
        return [str(v).strip()]

    strengths_list = _to_text_list(feedback_data.get("strengths", []))
    weaknesses_list = _to_text_list(feedback_data.get("weaknesses", []))
    suggestions_list = _to_text_list(feedback_data.get("suggestions", feedback_data.get("improvements", [])))

    skill_gaps = _normalize_skill_gaps(feedback_data.get("skill_gaps", []))

    strengths = "\n".join(strengths_list) if strengths_list else ""
    weaknesses = "\n".join(weaknesses_list) if weaknesses_list else ""
    suggestions = "\n".join(suggestions_list) if suggestions_list else ""

    @sync_to_async
    def _create_feedback():
        user = BotUser.objects.get(id=user_id)
        if submission_event_id is not None:
            event = (
                ProcessedSubmissionEvent.objects
                .select_related("challenge")
                .get(pk=submission_event_id, challenge__user_id=user_id)
            )
            challenge = event.challenge
            if challenge_key and challenge.challenge_key != challenge_key:
                raise ValueError("Submission event challenge does not match the requested challenge.")
        else:
            challenge = DailyChallenge.objects.filter(
                user=user,
                challenge_key=challenge_key,
            ).order_by("-date").first()
            if not challenge:
                today = timezone.localdate()
                challenge = DailyChallenge.objects.filter(user=user, date=today).first()
                if not challenge:
                    challenge = DailyChallenge.objects.create(
                        user=user,
                        challenge_key=challenge_key or "unknown",
                        title="(unknown)",
                        date=today,
                    )
        fb = CodeFeedback.objects.create(
            user=user,
            challenge=challenge,
            score=score,
            strengths=strengths,
            weaknesses=weaknesses,
            suggestions=suggestions,
            skill_gaps=skill_gaps,
        )
        if skill_gaps:
            from bot.services.skill_progress_service import record_skill_assessments_sync
            record_skill_assessments_sync(
                user.pk,
                challenge.pk,
                skill_gaps,
                source="local" if used_local else "ai",
                submission_event_id=submission_event_id,
            )
        return fb

    feedback_obj = await _create_feedback()
    logger.info("review_code_structured: saved feedback id=%s (used_local=%s)", feedback_obj.id, used_local)
    return feedback_obj, used_local
