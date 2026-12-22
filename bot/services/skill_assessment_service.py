"""Transactional orchestration for short, evidence-backed skill placement sessions."""
from uuid import UUID
from django.db import IntegrityError, transaction
from django.utils import timezone

from bot.models import BotUser, SkillAssessmentRun
from bot.skill_assessment_bank import QUESTIONS, public_question
from bot.services.skill_progress_service import record_skill_assessments_sync
from bot.skill_taxonomy import SKILL_CATALOG


def _session_payload(run: SkillAssessmentRun) -> dict | None:
    if not 0 <= run.current_question < len(QUESTIONS):
        return None
    return {"session_key": run.session_key.hex, "question": public_question(run.current_question)}


def start_skill_assessment_sync(telegram_id: int) -> dict | None:
    try:
        with transaction.atomic():
            user = BotUser.objects.select_for_update().filter(telegram_id=telegram_id).first()
            if user is None:
                return None
            SkillAssessmentRun.objects.filter(user=user, status="active").update(
                status="cancelled",
                updated_at=timezone.now(),
            )
            run = SkillAssessmentRun.objects.create(user=user)
            return _session_payload(run)
    except IntegrityError:
        # A concurrent start may win the unique-active-session constraint.
        active = SkillAssessmentRun.objects.filter(user__telegram_id=telegram_id, status="active").first()
        if active is not None:
            payload = _session_payload(active)
            if payload is not None:
                return payload
        raise


def answer_skill_assessment_sync(
    telegram_id: int,
    session_key: str,
    question_index: int,
    answer: str,
) -> dict:
    try:
        key = UUID(hex=session_key)
    except (TypeError, ValueError, AttributeError):
        return {"status": "not_found"}

    with transaction.atomic():
        run = (
            SkillAssessmentRun.objects.select_for_update()
            .select_related("user")
            .filter(user__telegram_id=telegram_id, session_key=key)
            .first()
        )
        if run is None:
            return {"status": "not_found"}
        if run.status != "active":
            return {"status": "already_completed" if run.status == "completed" else "cancelled", "summary": run.result_summary}
        if not 0 <= run.current_question < len(QUESTIONS):
            return {"status": "invalid_state"}
        if isinstance(question_index, bool) or not isinstance(question_index, int):
            return {"status": "invalid"}
        if question_index != run.current_question:
            return {"status": "stale", "question": public_question(run.current_question)}
        if not isinstance(answer, str) or answer not in QUESTIONS[run.current_question]["options"]:
            return {"status": "invalid"}

        answers = dict(run.answers) if isinstance(run.answers, dict) else {}
        answers[str(run.current_question)] = answer
        next_index = run.current_question + 1
        if next_index < len(QUESTIONS):
            run.answers = answers
            run.current_question = next_index
            run.save(update_fields=("answers", "current_question", "updated_at"))
            return {"status": "next", "question": public_question(next_index)}

        observations = []
        skills_summary = []
        correct_count = 0
        for index, question in enumerate(QUESTIONS):
            is_correct = answers.get(str(index)) == question["correct"]
            correct_count += int(is_correct)
            definition = SKILL_CATALOG[question["skill"]]
            observations.append({
                "skill": question["skill"],
                "severity": "low" if is_correct else "high",
                "confidence": 0.7,
                "evidence": (
                    f"Placement assessment: {'correct' if is_correct else 'incorrect'} "
                    f"answer for {definition.name}."
                ),
            })
            skills_summary.append({
                "skill": question["skill"],
                "name": definition.name,
                "correct": is_correct,
                "recommendation": "پایهٔ اولیه قابل قبول است؛ با تمرین عمیق‌تر تثبیتش کن."
                if is_correct else "این مبحث را در اولویت تمرین‌های بعدی قرار بده.",
                "explanation": question["explanation"],
            })

        record_skill_assessments_sync(
            user_id=run.user_id,
            challenge_id=None,
            skill_gaps=observations,
            source="assessment",
            assessment_run_id=run.pk,
        )
        summary = {
            "correct": correct_count,
            "total": len(QUESTIONS),
            "skills": skills_summary,
            "completed_at": timezone.now().isoformat(),
        }
        run.answers = answers
        run.current_question = len(QUESTIONS)
        run.status = "completed"
        run.result_summary = summary
        run.completed_at = timezone.now()
        run.save(update_fields=("answers", "current_question", "status", "result_summary", "completed_at", "updated_at"))
        return {"status": "completed", "summary": summary}


def cancel_skill_assessment_sync(telegram_id: int, session_key: str) -> bool:
    try:
        key = UUID(hex=session_key)
    except (TypeError, ValueError, AttributeError):
        return False
    return SkillAssessmentRun.objects.filter(
        user__telegram_id=telegram_id,
        session_key=key,
        status="active",
    ).update(status="cancelled", updated_at=timezone.now()) == 1



def cancel_active_skill_assessment_sync(telegram_id: int) -> int:
    return SkillAssessmentRun.objects.filter(
        user__telegram_id=telegram_id,
        status="active",
    ).update(status="cancelled", updated_at=timezone.now())
