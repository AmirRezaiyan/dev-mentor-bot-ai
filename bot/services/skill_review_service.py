"""Persistent spaced-repetition sessions for evidence-backed skills."""

import math
from datetime import timedelta
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from bot.models import BotUser, SkillAssessmentRun, SkillReviewRun, UserSkillProgress
from bot.skill_assessment_bank import (
    QUESTIONS_BY_ID,
    QUESTIONS_BY_SKILL,
    SKILL_KEYS,
    public_adaptive_question,
)

MAX_REVIEW_ITEMS = len(SKILL_KEYS)
MIN_EASE_FACTOR = 1.3
MAX_EASE_FACTOR = 3.0
MAX_INTERVAL_DAYS = 365


def _question_id_for_progress(progress: UserSkillProgress) -> str:
    """Choose a question near the current mastery level, rotating on repeats."""
    mastery = float(progress.mastery_score)
    preferred = "easy" if mastery < 0.40 else "medium" if mastery < 0.75 else "hard"
    question_id = QUESTIONS_BY_SKILL[progress.skill.key][preferred]
    if progress.last_review_question_id == question_id:
        alternate = {"easy": "medium", "medium": "hard", "hard": "medium"}[preferred]
        question_id = QUESTIONS_BY_SKILL[progress.skill.key][alternate]
    return question_id


def _question_for_position(review_plan: list, position: int) -> dict | None:
    if isinstance(position, bool) or not isinstance(position, int):
        return None
    if not isinstance(review_plan, list) or not 0 <= position < len(review_plan):
        return None
    item = review_plan[position]
    if not isinstance(item, dict):
        return None
    question_id = item.get("question_id")
    question = QUESTIONS_BY_ID.get(question_id) if isinstance(question_id, str) else None
    if question is None or question.get("skill") != item.get("skill_key"):
        return None
    return question


def _public_question(review_plan: list, position: int) -> dict | None:
    question = _question_for_position(review_plan, position)
    if question is None:
        return None
    return public_adaptive_question(question["id"], position, len(review_plan))


def _session_payload(run: SkillReviewRun, status: str = "started") -> dict | None:
    question = _public_question(run.review_plan, run.current_review)
    if question is None:
        return None
    return {
        "status": status,
        "session_key": run.session_key.hex,
        "question": question,
        "total": len(run.review_plan),
    }


def start_skill_review_sync(telegram_id: int) -> dict | None:
    """Start or resume a single active review queue for this Telegram user."""
    try:
        with transaction.atomic():
            user = BotUser.objects.filter(telegram_id=telegram_id).first()
            if user is None:
                return None

            active = SkillReviewRun.objects.filter(user=user, status="active").first()
            if active is not None:
                payload = _session_payload(active, status="resumed")
                if payload is not None:
                    return payload
                active.status = "cancelled"
                active.updated_at = timezone.now()
                active.save(update_fields=("status", "updated_at"))

            now = timezone.now()
            due_progress = list(
                UserSkillProgress.objects.filter(
                    user=user,
                    skill__key__in=SKILL_KEYS,
                    next_review_at__isnull=False,
                    next_review_at__lte=now,
                )
                .select_related("skill")
                .order_by("next_review_at", "-weakness_score", "skill__key")[:MAX_REVIEW_ITEMS]
            )
            if not due_progress:
                next_due = (
                    UserSkillProgress.objects.filter(
                        user=user,
                        skill__key__in=SKILL_KEYS,
                        next_review_at__isnull=False,
                    )
                    .order_by("next_review_at")
                    .values_list("next_review_at", flat=True)
                    .first()
                )
                return {"status": "no_due", "next_review_at": next_due}

            plan = [
                {
                    "progress_id": item.pk,
                    "skill_key": item.skill.key,
                    "question_id": _question_id_for_progress(item),
                }
                for item in due_progress
            ]
            run = SkillReviewRun.objects.create(user=user, review_plan=plan)
            return _session_payload(run)
    except IntegrityError:
        active = SkillReviewRun.objects.filter(
            user__telegram_id=telegram_id,
            status="active",
        ).first()
        if active is not None:
            payload = _session_payload(active, status="resumed")
            if payload is not None:
                return payload
        raise


def _next_review_schedule(progress: UserSkillProgress, correct: bool, now):
    """SM-2-inspired binary schedule: correct grows spacing; failure resets it."""
    ease = float(progress.review_ease_factor or 2.5)
    quality = 5 if correct else 2
    ease += 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)
    ease = round(max(MIN_EASE_FACTOR, min(MAX_EASE_FACTOR, ease)), 3)

    repetitions = int(progress.review_repetitions or 0)
    previous_interval = max(1, int(progress.review_interval_days or 1))
    if correct:
        interval = min(MAX_INTERVAL_DAYS, max(1, math.ceil(previous_interval * ease)))
        repetitions += 1
    else:
        repetitions = 0
        interval = 1

    progress.review_ease_factor = ease
    progress.review_repetitions = repetitions
    progress.review_interval_days = interval
    progress.last_reviewed_at = now
    progress.next_review_at = now + timedelta(days=interval)


def _stale_result(run_id: int) -> dict:
    latest = SkillReviewRun.objects.filter(pk=run_id).first()
    if latest is None:
        return {"status": "not_found"}
    if latest.status == "completed":
        return {"status": "already_completed", "summary": latest.result_summary}
    if latest.status != "active":
        return {"status": "cancelled"}
    return {"status": "stale"}


def answer_skill_review_sync(
    telegram_id: int,
    session_key: str,
    review_index: int,
    answer: str,
) -> dict:
    try:
        key = UUID(hex=session_key)
    except (TypeError, ValueError, AttributeError):
        return {"status": "not_found"}

    with transaction.atomic():
        run = SkillReviewRun.objects.filter(
            user__telegram_id=telegram_id,
            session_key=key,
        ).first()
        if run is None:
            return {"status": "not_found"}
        if run.status != "active":
            return {
                "status": "already_completed" if run.status == "completed" else "cancelled",
                "summary": run.result_summary,
            }
        if (
            not isinstance(run.review_plan, list)
            or not run.review_plan
            or isinstance(run.current_review, bool)
            or not isinstance(run.current_review, int)
            or not 0 <= run.current_review < len(run.review_plan)
        ):
            return {"status": "invalid_state"}
        if isinstance(review_index, bool) or not isinstance(review_index, int):
            return {"status": "invalid"}
        if review_index != run.current_review:
            return {"status": "stale"}

        position = run.current_review
        item = run.review_plan[position]
        question = _question_for_position(run.review_plan, position)
        if question is None or not isinstance(item, dict):
            return {"status": "invalid_state"}
        if not isinstance(answer, str) or answer not in question["options"]:
            return {"status": "invalid"}

        progress = (
            UserSkillProgress.objects.select_for_update()
            .select_related("skill")
            .filter(pk=item.get("progress_id"), user=run.user, skill__key=item.get("skill_key"))
            .first()
        )
        if progress is None:
            return {"status": "invalid_state"}

        is_correct = answer == question["correct"]
        now = timezone.now()
        _next_review_schedule(progress, is_correct, now)
        progress.last_review_question_id = question["id"]

        answers = dict(run.answers) if isinstance(run.answers, dict) else {}
        answers[str(position)] = {
            "skill_key": question["skill"],
            "question_id": question["id"],
            "answer": answer,
            "correct": is_correct,
        }
        skill_result = {
            "skill_key": question["skill"],
            "correct": is_correct,
            "correct_option": question["options"][question["correct"]],
            "explanation": question["explanation"],
            "interval_days": progress.review_interval_days,
            "next_review_at": progress.next_review_at.isoformat(),
        }
        results = list(run.result_summary.get("reviews", [])) if isinstance(run.result_summary, dict) else []
        results.append(skill_result)
        correct_total = sum(1 for value in answers.values() if isinstance(value, dict) and value.get("correct") is True)
        next_position = position + 1
        completed = next_position >= len(run.review_plan)
        summary = {
            "correct": correct_total,
            "total": len(run.review_plan),
            "reviews": results,
            "completed_at": now.isoformat() if completed else None,
        }

        updates = {
            "answers": answers,
            "current_review": next_position,
            "result_summary": summary,
            "updated_at": now,
        }
        if completed:
            updates.update({"status": "completed", "result_summary": summary, "completed_at": now})
        if SkillReviewRun.objects.filter(
            pk=run.pk,
            status="active",
            current_review=position,
        ).update(**updates) != 1:
            return _stale_result(run.pk)

        progress.save(update_fields=(
            "review_interval_days", "review_repetitions", "review_ease_factor",
            "last_reviewed_at", "next_review_at", "last_review_question_id", "updated_at",
        ))
        if completed:
            return {"status": "completed", "summary": summary}

        next_question = _public_question(run.review_plan, next_position)
        if next_question is None:
            raise ValueError("Review session contains an invalid next question.")
        return {"status": "next", "question": next_question}


def cancel_latest_skill_session_sync(telegram_id: int) -> str | None:
    """Cancel the most recently started active assessment or review session."""
    with transaction.atomic():
        assessment = SkillAssessmentRun.objects.filter(
            user__telegram_id=telegram_id,
            status="active",
        ).order_by("-created_at", "-id").first()
        review = SkillReviewRun.objects.filter(
            user__telegram_id=telegram_id,
            status="active",
        ).order_by("-created_at", "-id").first()

        if assessment is None and review is None:
            return None
        if review is not None and (
            assessment is None or (review.created_at, review.pk) >= (assessment.created_at, assessment.pk)
        ):
            changed = SkillReviewRun.objects.filter(pk=review.pk, status="active").update(
                status="cancelled",
                updated_at=timezone.now(),
            )
            return "review" if changed else None

        changed = SkillAssessmentRun.objects.filter(pk=assessment.pk, status="active").update(
            status="cancelled",
            updated_at=timezone.now(),
        )
        return "assessment" if changed else None


def cancel_skill_review_sync(telegram_id: int, session_key: str) -> bool:
    try:
        key = UUID(hex=session_key)
    except (TypeError, ValueError, AttributeError):
        return False
    return SkillReviewRun.objects.filter(
        user__telegram_id=telegram_id,
        session_key=key,
        status="active",
    ).update(status="cancelled", updated_at=timezone.now()) == 1
