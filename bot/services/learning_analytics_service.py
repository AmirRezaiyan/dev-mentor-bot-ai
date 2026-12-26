"""Read-only, user-scoped learning analytics assembled from existing learning records."""

from datetime import datetime, time, timedelta

from django.db.models import Avg, Count, Q
from django.utils import timezone

from bot.models import (
    BotUser,
    ChallengeAttempt,
    CodeFeedback,
    LearningRoadmap,
    ProcessedSubmissionEvent,
    ProjectMilestone,
    RoadmapNode,
    SkillAssessment,
    StandaloneCodeReview,
    UserProject,
    UserSkillProgress,
)
from bot.skill_assessment_bank import SKILL_KEYS


def _day_start(day):
    """Return midnight for a local calendar day as an aware datetime."""
    return timezone.make_aware(datetime.combine(day, time.min))


def _local_dates(values) -> set:
    """Convert aware timestamps to local dates without relying on DB date casts."""
    return {
        timezone.localtime(value).date()
        for value in values
        if value is not None
    }


def get_learning_analytics_sync(telegram_id: int, *, now=None) -> dict | None:
    """Build a bounded analytics snapshot for one Telegram user.

    All metrics are derived from existing records. No events or progress rows are
    created or modified. Activity days are the union of persisted learning events,
    so multiple actions on one calendar day count once.
    """
    user = BotUser.objects.filter(telegram_id=telegram_id).only("id").first()
    if user is None:
        return None

    now = now or timezone.now()
    if timezone.is_naive(now):
        now = timezone.make_aware(now)

    today = timezone.localdate(now)
    start_7 = today - timedelta(days=6)
    start_30 = today - timedelta(days=29)
    previous_7_start = today - timedelta(days=13)
    end_exclusive = today + timedelta(days=1)

    start_30_at = _day_start(start_30)
    start_7_at = _day_start(start_7)
    end_at = _day_start(end_exclusive)

    attempt_dates_30 = set(
        ChallengeAttempt.objects.filter(
            user_id=user.pk,
            date__gte=start_30,
            date__lt=end_exclusive,
        ).values_list("date", flat=True)
    )
    completed_7 = sum(day >= start_7 for day in attempt_dates_30)
    completed_30 = len(attempt_dates_30)
    completed_previous_7 = ChallengeAttempt.objects.filter(
        user_id=user.pk,
        date__gte=previous_7_start,
        date__lt=start_7,
    ).count()
    lifetime_completed = ChallengeAttempt.objects.filter(user_id=user.pk).count()

    submission_events = list(
        ProcessedSubmissionEvent.objects.filter(
            challenge__user_id=user.pk,
            created_at__gte=start_30_at,
            created_at__lt=end_at,
        ).values_list("created_at", "was_successful")
    )
    submission_dates = _local_dates(created_at for created_at, _ in submission_events)
    submissions_7 = sum(
        timezone.localtime(created_at).date() >= start_7
        for created_at, _ in submission_events
    )
    accepted_30 = sum(was_successful is True for _, was_successful in submission_events)
    rejected_30 = len(submission_events) - accepted_30
    acceptance_rate_30 = (
        round(accepted_30 * 100 / len(submission_events), 1)
        if submission_events
        else None
    )

    assessment_dates = _local_dates(
        SkillAssessment.objects.filter(
            user_id=user.pk,
            created_at__gte=start_30_at,
            created_at__lt=end_at,
        ).values_list("created_at", flat=True)
    )
    feedback_dates = _local_dates(
        CodeFeedback.objects.filter(
            user_id=user.pk,
            created_at__gte=start_30_at,
            created_at__lt=end_at,
        ).values_list("created_at", flat=True)
    )
    standalone_review_dates = _local_dates(
        StandaloneCodeReview.objects.filter(
            user_id=user.pk,
            created_at__gte=start_30_at,
            created_at__lt=end_at,
        ).values_list("created_at", flat=True)
    )

    progress = UserSkillProgress.objects.filter(
        user_id=user.pk,
        assessment_count__gte=1,
    ).select_related("skill")
    skill_stats = progress.aggregate(
        evaluated=Count("pk"),
        average_mastery=Avg("mastery_score"),
        improving=Count("pk", filter=Q(trend="improving")),
        declining=Count("pk", filter=Q(trend="declining")),
        needs_practice=Count("pk", filter=Q(weakness_score__gte=0.25)),
    )
    strongest_row = (
        progress.order_by("-mastery_score", "skill__name")
        .values("skill__name", "mastery_score")
        .first()
    )
    priority_row = (
        progress.filter(weakness_score__gte=0.25)
        .order_by("-weakness_score", "-assessment_count", "skill__name")
        .values("skill__name", "weakness_score", "trend")
        .first()
    )
    reviewable_progress = progress.filter(
        skill__key__in=SKILL_KEYS,
        next_review_at__isnull=False,
    )
    reviews_due = reviewable_progress.filter(next_review_at__lte=now).count()
    next_review_at = (
        reviewable_progress.filter(next_review_at__gt=now)
        .order_by("next_review_at")
        .values_list("next_review_at", flat=True)
        .first()
    )
    last_review_dates = _local_dates(
        progress.filter(
            last_reviewed_at__gte=start_30_at,
            last_reviewed_at__lt=end_at,
        ).values_list("last_reviewed_at", flat=True)
    )

    active_roadmap = (
        LearningRoadmap.objects.filter(user_id=user.pk, status="active")
        .order_by("-created_at", "-id")
        .first()
    )
    if active_roadmap is None:
        roadmap_stats = {
            "active": False,
            "title": None,
            "total_nodes": 0,
            "completed_nodes": 0,
            "in_progress_nodes": 0,
            "completion_percent": 0,
        }
    else:
        node_counts = RoadmapNode.objects.filter(roadmap=active_roadmap).aggregate(
            total=Count("pk"),
            completed=Count("pk", filter=Q(status="completed")),
            in_progress=Count("pk", filter=Q(status="in_progress")),
        )
        total_nodes = node_counts["total"] or 0
        completed_nodes = node_counts["completed"] or 0
        roadmap_stats = {
            "active": True,
            "title": active_roadmap.target_role,
            "total_nodes": total_nodes,
            "completed_nodes": completed_nodes,
            "in_progress_nodes": node_counts["in_progress"] or 0,
            "completion_percent": round(completed_nodes * 100 / total_nodes) if total_nodes else 0,
        }

    active_projects = UserProject.objects.filter(user_id=user.pk, status="active")
    project_count = active_projects.count()
    milestone_counts = ProjectMilestone.objects.filter(project__in=active_projects).aggregate(
        total=Count("pk"),
        completed=Count("pk", filter=Q(status="completed")),
    )
    total_milestones = milestone_counts["total"] or 0
    completed_milestones = milestone_counts["completed"] or 0
    project_stats = {
        "active_count": project_count,
        "milestones_total": total_milestones,
        "milestones_completed": completed_milestones,
        "completion_percent": (
            round(completed_milestones * 100 / total_milestones)
            if total_milestones
            else 0
        ),
    }

    roadmap_completion_dates = _local_dates(
        RoadmapNode.objects.filter(
            roadmap__user_id=user.pk,
            completed_at__gte=start_30_at,
            completed_at__lt=end_at,
        ).values_list("completed_at", flat=True)
    )
    project_completion_dates = _local_dates(
        ProjectMilestone.objects.filter(
            project__user_id=user.pk,
            completed_at__gte=start_30_at,
            completed_at__lt=end_at,
        ).values_list("completed_at", flat=True)
    )

    activity_dates_30 = set(attempt_dates_30)
    activity_dates_30.update(submission_dates)
    activity_dates_30.update(assessment_dates)
    activity_dates_30.update(feedback_dates)
    activity_dates_30.update(standalone_review_dates)
    activity_dates_30.update(last_review_dates)
    activity_dates_30.update(roadmap_completion_dates)
    activity_dates_30.update(project_completion_dates)

    average_mastery = skill_stats["average_mastery"]
    return {
        "as_of": now,
        "activity": {
            "active_days_7": sum(day >= start_7 for day in activity_dates_30),
            "active_days_30": len(activity_dates_30),
        },
        "challenges": {
            "completed_7": completed_7,
            "completed_30": completed_30,
            "completed_previous_7": completed_previous_7,
            "change_7": completed_7 - completed_previous_7,
            "lifetime_completed": lifetime_completed,
        },
        "submissions": {
            "attempts_7": submissions_7,
            "attempts_30": len(submission_events),
            "accepted_30": accepted_30,
            "rejected_30": rejected_30,
            "acceptance_rate_30": acceptance_rate_30,
        },
        "skills": {
            "evaluated": skill_stats["evaluated"] or 0,
            "average_mastery_percent": round(float(average_mastery) * 100, 1) if average_mastery is not None else None,
            "improving": skill_stats["improving"] or 0,
            "declining": skill_stats["declining"] or 0,
            "needs_practice": skill_stats["needs_practice"] or 0,
            "strongest": (
                {
                    "name": strongest_row["skill__name"],
                    "mastery_percent": round(float(strongest_row["mastery_score"]) * 100, 1),
                }
                if strongest_row
                else None
            ),
            "priority": (
                {
                    "name": priority_row["skill__name"],
                    "weakness_percent": round(float(priority_row["weakness_score"]) * 100, 1),
                    "trend": priority_row["trend"],
                }
                if priority_row
                else None
            ),
            "assessments_30": len(assessment_dates),
            "reviews_due": reviews_due,
            "next_review_at": next_review_at,
        },
        "roadmap": roadmap_stats,
        "projects": project_stats,
    }
