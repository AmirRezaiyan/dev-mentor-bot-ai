"""Persistence and aggregation for evidence-based per-skill progress."""

import math
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from bot.models import (
    LearningSkill,
    ProcessedSubmissionEvent,
    SkillAssessment,
    SkillReviewRun,
    UserSkillProgress,
)
from bot.skill_taxonomy import SKILL_CATALOG


def _initial_review_interval(weakness_score: float) -> int:
    """Use aggregated weakness, not the most recent individual severity."""
    if weakness_score >= 0.55:
        return 1
    if weakness_score >= 0.25:
        return 3
    return 6


_SEVERITY_PENALTY = {"low": 0.25, "medium": 0.5, "high": 0.8}


def _trend_for(values):
    if len(values) < 4:
        return "stable"
    recent = sum(values[:2]) / 2
    previous = sum(values[2:4]) / 2
    delta = recent - previous
    if delta >= 0.08:
        return "improving"
    if delta <= -0.08:
        return "declining"
    return "stable"


@transaction.atomic
def record_skill_assessments_sync(
    user_id: int,
    challenge_id: int | None,
    skill_gaps: list,
    source: str = "ai",
    *,
    submission_event_id: int | None = None,
    assessment_run_id: int | None = None,
) -> int:
    """Persist validated gaps once per submission event and refresh user aggregates.

    Supplying a submission event distinguishes separate attempts on the same challenge.
    Omitting it preserves the legacy challenge-level idempotency behavior.
    """
    if assessment_run_id is not None:
        from bot.models import SkillAssessmentRun
        if challenge_id is not None or submission_event_id is not None:
            raise ValueError("Placement assessment cannot be attached to a challenge event.")
        if not SkillAssessmentRun.objects.filter(pk=assessment_run_id, user_id=user_id).exists():
            raise ValueError("Assessment run does not belong to this user.")
    elif submission_event_id is not None:
        if challenge_id is None:
            raise ValueError("A submission event requires a challenge.")
        event_exists = ProcessedSubmissionEvent.objects.filter(
            pk=submission_event_id,
            challenge_id=challenge_id,
            challenge__user_id=user_id,
        ).exists()
        if not event_exists:
            raise ValueError("Submission event does not belong to this user challenge.")
    elif challenge_id is None:
        raise ValueError("A challenge is required for challenge-based skill assessments.")
    if not isinstance(skill_gaps, list):
        return 0
    normalized_source = source if isinstance(source, str) and source in {"ai", "local", "assessment"} else "ai"
    created = []
    for gap in skill_gaps[:10]:
        if not isinstance(gap, dict):
            continue
        skill_key = gap.get("skill")
        if not isinstance(skill_key, str):
            continue
        definition = SKILL_CATALOG.get(skill_key)
        if definition is None:
            continue
        severity = gap.get("severity")
        confidence = gap.get("confidence")
        evidence = gap.get("evidence", "")
        if (
            not isinstance(severity, str)
            or severity not in {"low", "medium", "high"}
            or isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not isinstance(evidence, str)
        ):
            continue
        try:
            confidence_value = float(confidence)
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(confidence_value) or not 0.0 <= confidence_value <= 1.0:
            continue
        skill, _ = LearningSkill.objects.get_or_create(
            key=definition.key,
            defaults={
                "name": definition.name,
                "description": "",
                "category": definition.category,
                "aliases": list(definition.aliases),
            },
        )

        if assessment_run_id is not None:
            lookup = {"assessment_run_id": assessment_run_id, "skill": skill}
        elif submission_event_id is not None:
            lookup = {"submission_event_id": submission_event_id, "skill": skill}
        else:
            lookup = {"user_id": user_id, "challenge_id": challenge_id, "skill": skill}
        defaults = {
            "user_id": user_id,
            "challenge_id": challenge_id,
            "assessment_run_id": assessment_run_id,
            "severity": severity,
            "confidence": round(confidence_value, 3),
            "evidence": evidence[:500],
            "source": normalized_source,
        }
        try:
            assessment, was_created = SkillAssessment.objects.get_or_create(
                **lookup,
                defaults=defaults,
            )
        except IntegrityError:
            was_created = False
            assessment = SkillAssessment.objects.filter(**lookup).first()
        if was_created and assessment:
            created.append(skill)

    rescheduled_progress_ids = set()
    for skill in created:
        progress, _ = UserSkillProgress.objects.select_for_update().get_or_create(
            user_id=user_id,
            skill=skill,
            defaults={"mastery_score": 0.5, "weakness_score": 0.0},
        )
        assessments = list(
            SkillAssessment.objects.filter(user_id=user_id, skill=skill)
            .order_by("-created_at", "-id")[:10]
        )
        observations = [
            max(0.0, min(1.0, 1.0 - _SEVERITY_PENALTY[item.severity] * item.confidence))
            for item in assessments
        ]
        if not observations:
            continue
        mastery = sum(observations) / len(observations)
        progress.mastery_score = round(mastery, 4)
        progress.weakness_score = round(1.0 - mastery, 4)
        progress.assessment_count = SkillAssessment.objects.filter(user_id=user_id, skill=skill).count()
        progress.trend = _trend_for(observations)
        progress.last_assessed_at = assessments[0].created_at
        # New diagnostic evidence restarts the review schedule for this skill.
        initial_interval = _initial_review_interval(progress.weakness_score)
        progress.review_interval_days = initial_interval
        progress.review_repetitions = 0
        progress.review_ease_factor = 2.5
        progress.next_review_at = timezone.now() + timedelta(days=initial_interval)
        progress.last_review_question_id = ""
        rescheduled_progress_ids.add(progress.pk)
        progress.save(update_fields=(
            "mastery_score", "weakness_score", "assessment_count",
            "trend", "last_assessed_at", "review_interval_days",
            "review_repetitions", "review_ease_factor", "next_review_at",
            "last_review_question_id", "updated_at",
        ))

    if rescheduled_progress_ids:
        now = timezone.now()
        for run in SkillReviewRun.objects.filter(user_id=user_id, status="active"):
            plan = run.review_plan if isinstance(run.review_plan, list) else []
            current = run.current_review
            if isinstance(current, bool) or not isinstance(current, int) or current < 0:
                current = 0
            has_outdated_pending_item = any(
                index >= current
                and isinstance(item, dict)
                and item.get("progress_id") in rescheduled_progress_ids
                for index, item in enumerate(plan)
            )
            if has_outdated_pending_item:
                run.status = "cancelled"
                run.updated_at = now
                run.save(update_fields=("status", "updated_at"))
    return len(created)


def get_skill_progress_sync(user_id: int, limit: int = 20):
    return list(
        UserSkillProgress.objects.filter(user_id=user_id)
        .select_related("skill")
        .order_by("-weakness_score", "skill__name")[:max(1, min(limit, 50))]
    )


def get_priority_skill_gaps_sync(user_id: int, limit: int = 5):
    return list(
        UserSkillProgress.objects.filter(
            user_id=user_id,
            assessment_count__gte=1,
            weakness_score__gte=0.25,
        )
        .select_related("skill")
        .order_by("-weakness_score", "-assessment_count", "skill__name")[:max(1, min(limit, 5))]
    )
