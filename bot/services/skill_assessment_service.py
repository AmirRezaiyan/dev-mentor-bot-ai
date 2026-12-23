"""Adaptive, transactional orchestration for Smart Skill Assessment."""

from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from bot.models import BotUser, SkillAssessmentRun, UserSkillProgress
from bot.skill_assessment_bank import (
    DIFFICULTY_LABELS,
    DIFFICULTY_ORDER,
    QUESTIONS_BY_ID,
    QUESTIONS_BY_SKILL,
    SKILL_KEYS,
    public_adaptive_question,
)
from bot.services.skill_progress_service import record_skill_assessments_sync
from bot.skill_taxonomy import SKILL_CATALOG


QUESTIONS_PER_SKILL = 2
TOTAL_QUESTIONS = len(SKILL_KEYS) * QUESTIONS_PER_SKILL


def _initial_difficulty(mastery_score: float | None) -> str:
    if mastery_score is None:
        return "medium"
    if mastery_score <= 0.55:
        return "easy"
    if mastery_score >= 0.80:
        return "hard"
    return "medium"


def _followup_difficulty(difficulty: str, correct: bool) -> str:
    index = DIFFICULTY_ORDER.index(difficulty)
    next_index = min(len(DIFFICULTY_ORDER) - 1, index + 1) if correct else max(0, index - 1)
    return DIFFICULTY_ORDER[next_index]


def _build_question_plan(user_id: int) -> list[dict]:
    progress = {
        item.skill.key: item
        for item in UserSkillProgress.objects.filter(
            user_id=user_id,
            skill__key__in=SKILL_KEYS,
        ).select_related("skill")
    }
    original_order = {skill: index for index, skill in enumerate(SKILL_KEYS)}

    def priority(skill: str):
        item = progress.get(skill)
        if item is None:
            return (1, 0.0, 0, original_order[skill])
        weakness = float(item.weakness_score)
        if weakness >= 0.25:
            return (0, -weakness, -item.assessment_count, original_order[skill])
        # Topics with solid existing evidence are kept after weak and unassessed skills.
        return (2, -weakness, -item.assessment_count, original_order[skill])

    plan = []
    for skill in sorted(SKILL_KEYS, key=priority):
        item = progress.get(skill)
        mastery = float(item.mastery_score) if item is not None else None
        difficulty = _initial_difficulty(mastery)
        plan.append({
            "skill": skill,
            "initial_difficulty": difficulty,
            "initial_question_id": QUESTIONS_BY_SKILL[skill][difficulty],
            "followup_question_id": None,
        })
    return plan


def _question_id_for_position(question_plan: list, position: int) -> str | None:
    if isinstance(position, bool) or not isinstance(position, int) or not 0 <= position < len(question_plan) * QUESTIONS_PER_SKILL:
        return None
    skill_plan = question_plan[position // QUESTIONS_PER_SKILL]
    if not isinstance(skill_plan, dict):
        return None
    key = "initial_question_id" if position % QUESTIONS_PER_SKILL == 0 else "followup_question_id"
    question_id = skill_plan.get(key)
    return question_id if isinstance(question_id, str) and question_id in QUESTIONS_BY_ID else None


def _public_question_for_position(question_plan: list, position: int) -> dict | None:
    question_id = _question_id_for_position(question_plan, position)
    if question_id is None:
        return None
    return public_adaptive_question(question_id, position, len(question_plan) * QUESTIONS_PER_SKILL)


def _session_payload(run: SkillAssessmentRun) -> dict | None:
    question = _public_question_for_position(run.question_plan, run.current_question)
    if question is None:
        return None
    return {"session_key": run.session_key.hex, "question": question}


def _compare_and_set_run(
    run: SkillAssessmentRun,
    *,
    expected_question: int,
    answers: dict,
    next_question: int,
    question_plan: list | None = None,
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
    if question_plan is not None:
        updates["question_plan"] = question_plan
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
    question = _public_question_for_position(latest.question_plan, latest.current_question)
    if question is None:
        return {"status": "invalid_state"}
    return {"status": "stale", "question": question}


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
            plan = _build_question_plan(user.pk)
            run = SkillAssessmentRun.objects.create(user=user, question_plan=plan)
            return _session_payload(run)
    except IntegrityError:
        # A concurrent start may win the unique-active-session constraint.
        active = SkillAssessmentRun.objects.filter(
            user__telegram_id=telegram_id,
            status="active",
        ).first()
        if active is not None:
            payload = _session_payload(active)
            if payload is not None:
                return payload
        raise


def _build_skill_results(plan: list, answers: dict) -> tuple[list[dict], list[dict], int]:
    observations = []
    skill_results = []
    total_correct = 0

    for skill_index, item in enumerate(plan):
        skill = item["skill"]
        start_position = skill_index * QUESTIONS_PER_SKILL
        skill_answers = [
            answers.get(str(position), {})
            for position in range(start_position, start_position + QUESTIONS_PER_SKILL)
        ]
        correct_count = sum(bool(answer.get("correct")) for answer in skill_answers)
        total_correct += correct_count
        selected_questions = [
            QUESTIONS_BY_ID[answer["question_id"]]
            for answer in skill_answers
            if isinstance(answer, dict) and answer.get("question_id") in QUESTIONS_BY_ID
        ]
        if len(selected_questions) != QUESTIONS_PER_SKILL:
            raise ValueError("Assessment run is missing a required skill answer.")

        difficulties = [question["difficulty"] for question in selected_questions]
        highest_level = max(difficulties, key=DIFFICULTY_ORDER.index)
        if correct_count == 2:
            severity, confidence = "low", 0.75
            level = "strong"
            recommendation = "پایهٔ خوبی نشان دادی؛ با مسئله‌های ترکیبی و کاربردی این مهارت را عمیق‌تر کن."
        elif correct_count == 1:
            severity, confidence = "medium", 0.70
            level = "developing"
            recommendation = "بخشی از مفهوم را می‌دانی؛ تمرین هدفمند روی مواردی که اشتباه کردی مفید است."
        else:
            severity, confidence = "high", 0.75
            level = "needs_practice"
            recommendation = "این مهارت فعلاً اولویت مناسبی برای تمرین‌های بعدی است."
        definition = SKILL_CATALOG[skill]
        explanation = " ".join(question["explanation"] for question in selected_questions)
        observations.append({
            "skill": skill,
            "severity": severity,
            "confidence": confidence,
            "evidence": (
                f"Adaptive placement: {correct_count}/{QUESTIONS_PER_SKILL} correct; "
                f"question difficulties: {', '.join(difficulties)}."
            ),
        })
        skill_results.append({
            "skill": skill,
            "name": definition.name,
            "correct": correct_count == QUESTIONS_PER_SKILL,
            "correct_count": correct_count,
            "total": QUESTIONS_PER_SKILL,
            "level": level,
            "highest_difficulty": highest_level,
            "highest_difficulty_label": DIFFICULTY_LABELS[highest_level],
            "recommendation": recommendation,
            "explanation": explanation,
        })
    return observations, skill_results, total_correct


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
            return {
                "status": "already_completed" if run.status == "completed" else "cancelled",
                "summary": run.result_summary,
            }
        if (
            not isinstance(run.question_plan, list)
            or len(run.question_plan) != len(SKILL_KEYS)
            or not 0 <= run.current_question < TOTAL_QUESTIONS
        ):
            return {"status": "invalid_state"}
        if isinstance(question_index, bool) or not isinstance(question_index, int):
            return {"status": "invalid"}
        if question_index != run.current_question:
            return {
                "status": "stale",
                "question": _public_question_for_position(run.question_plan, run.current_question),
            }

        position = run.current_question
        skill_plan = run.question_plan[position // QUESTIONS_PER_SKILL]
        question_id = _question_id_for_position(run.question_plan, position)
        question = QUESTIONS_BY_ID.get(question_id)
        if question is None or not isinstance(skill_plan, dict):
            return {"status": "invalid_state"}
        if not isinstance(answer, str) or answer not in question["options"]:
            return {"status": "invalid"}

        answers = dict(run.answers) if isinstance(run.answers, dict) else {}
        is_correct = answer == question["correct"]
        answers[str(position)] = {
            "skill": question["skill"],
            "question_id": question_id,
            "answer": answer,
            "correct": is_correct,
        }
        plan = [dict(item) for item in run.question_plan]

        if position % QUESTIONS_PER_SKILL == 0:
            followup_difficulty = _followup_difficulty(question["difficulty"], is_correct)
            plan[position // QUESTIONS_PER_SKILL]["followup_question_id"] = (
                QUESTIONS_BY_SKILL[question["skill"]][followup_difficulty]
            )

        next_position = position + 1
        if next_position < TOTAL_QUESTIONS:
            updated = _compare_and_set_run(
                run,
                expected_question=position,
                answers=answers,
                next_question=next_position,
                question_plan=plan,
            )
            if not updated:
                return _answer_conflict_result(run.pk)
            next_question = _public_question_for_position(plan, next_position)
            if next_question is None:
                return {"status": "invalid_state"}
            return {"status": "next", "question": next_question}

        observations, skill_results, total_correct = _build_skill_results(plan, answers)
        completed_at = timezone.now()
        summary = {
            "correct": total_correct,
            "total": TOTAL_QUESTIONS,
            "skills": skill_results,
            "completed_at": completed_at.isoformat(),
            "adaptive": True,
        }
        updated = _compare_and_set_run(
            run,
            expected_question=position,
            answers=answers,
            next_question=TOTAL_QUESTIONS,
            question_plan=plan,
            status="completed",
            result_summary=summary,
            completed_at=completed_at,
        )
        if not updated:
            return _answer_conflict_result(run.pk)

        # The completion transition and per-skill observations commit atomically.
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
