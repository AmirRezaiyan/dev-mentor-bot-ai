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


def _compare_and_set_run(
    run: SkillAssessmentRun,
    *,
    expected_question: int,
    answers: dict,
    next_question: int,
    status: str = "active",
    result_summary: dict | None = None,
    completed_at=None,
) -> int:
    """Apply one answer only if no competing callback has advanced this run."""
    now = completed_at or timezone.now()
    updates = {
        "answers": answers,
        "current_question": next_question,
        "updated_at": now,
    }
    if status != "active":
        updates.update({
            "status": status,
            "result_summary": result_summary or {},
            "completed_at": completed_at,
        })
    return SkillAssessmentRun.objects.filter(
        pk=run.pk,
        status="active",
        current_question=expected_question,
    ).update(**updates)


def _answer_conflict_result(run_id: int) -> dict:
    latest = SkillAssessmentRun.objects.filter(pk=run_id).first()
    if latest is None:
        return {"status": "not_found"}
    if latest.status == "completed":
        return {"status": "already_completed", "summary": latest.result_summary}
    if latest.status != "active":
        return {"status": "cancelled", "summary": latest.result_summary}
    if not 0 <= latest.current_question < len(QUESTIONS):
        return {"status": "invalid_state"}
    return {"status": "stale", "question": public_question(latest.current_question)}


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
            updated = _compare_and_set_run(
                run,
                expected_question=question_index,
                answers=answers,
                next_question=next_index,
            )
            if not updated:
                return _answer_conflict_result(run.pk)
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

        completed_at = timezone.now()
        summary = {
            "correct": correct_count,
            "total": len(QUESTIONS),
            "skills": skills_summary,
            "completed_at": completed_at.isoformat(),
        }
        updated = _compare_and_set_run(
            run,
            expected_question=question_index,
            answers=answers,
            next_question=len(QUESTIONS),
            status="completed",
            result_summary=summary,
            completed_at=completed_at,
        )
        if not updated:
            return _answer_conflict_result(run.pk)

        # Keep the run transition and its skill observations in one transaction:
        # a failure here rolls the completion update back and allows a safe retry.
        record_skill_assessments_sync(
            user_id=run.user_id,
            challenge_id=None,
            skill_gaps=observations,
            source="assessment",
            assessment_run_id=run.pk,
        )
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
