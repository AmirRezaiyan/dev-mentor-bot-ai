from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify
import uuid

DIFFICULTY_CHOICES = [
    ("easy", "Easy"),
    ("medium", "Medium"),
    ("hard", "Hard"),
]


class BotUser(models.Model):
    telegram_id = models.BigIntegerField(unique=True)
    username = models.CharField(max_length=150, null=True, blank=True)

    primary_language = models.CharField(max_length=100, null=True, blank=True)
    EXPERIENCE_CHOICES = [
        ("junior", "Junior"),
        ("mid", "Mid"),
        ("senior", "Senior"),
    ]
    experience_level = models.CharField(max_length=10, choices=EXPERIENCE_CHOICES, null=True, blank=True)
    goal = models.CharField(max_length=300, null=True, blank=True)
    adaptive_difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default="medium")
    adaptive_difficulty_updated_at = models.DateTimeField(null=True, blank=True)

    debug_mode = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.telegram_id} ({self.username})"


class LearningSkill(models.Model):
    key = models.CharField(max_length=80, unique=True)
    revision = models.PositiveIntegerField(default=1)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=40)
    aliases = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=("category", "is_active"))]
        ordering = ("name", "id")

    def __str__(self):
        return self.name


class BotUserSkill(models.Model):
    PROFICIENCY_CHOICES = (
        ("beginner", "Beginner"),
        ("intermediate", "Intermediate"),
        ("advanced", "Advanced"),
    )
    SOURCE_CHOICES = (
        ("self_reported", "Self reported"),
        ("roadmap_completed", "Roadmap completed"),
    )

    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="known_skills")
    skill = models.ForeignKey(LearningSkill, on_delete=models.PROTECT, related_name="learners")
    proficiency = models.CharField(max_length=16, choices=PROFICIENCY_CHOICES, null=True, blank=True)
    source = models.CharField(max_length=24, choices=SOURCE_CHOICES, default="self_reported")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "skill"), name="unique_bot_user_skill"),
        ]
        indexes = [models.Index(fields=("user", "source"))]


class LearningRoadmap(models.Model):
    STATUS_CHOICES = (("active", "Active"), ("archived", "Archived"))

    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="learning_roadmaps")
    target_role = models.CharField(max_length=300)
    template_key = models.CharField(max_length=100)
    template_version = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="active")
    profile_snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user",),
                condition=Q(status="active"),
                name="unique_active_roadmap_per_user",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("active", "archived")),
                name="learningroadmap_valid_status",
            ),
        ]
        indexes = [models.Index(fields=("user", "status"))]
        ordering = ("-created_at", "-id")


class RoadmapNode(models.Model):
    STATUS_CHOICES = (
        ("locked", "Locked"),
        ("available", "Available"),
        ("in_progress", "In progress"),
        ("completed", "Completed"),
    )

    roadmap = models.ForeignKey(LearningRoadmap, on_delete=models.CASCADE, related_name="nodes")
    skill = models.ForeignKey(
        LearningSkill,
        on_delete=models.SET_NULL,
        related_name="roadmap_nodes",
        null=True,
        blank=True,
    )
    node_key = models.CharField(max_length=80)
    skill_revision = models.PositiveIntegerField(default=1)
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    objectives = models.JSONField(default=list, blank=True)
    position = models.PositiveIntegerField()
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default="medium")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="locked")
    completed_at = models.DateTimeField(null=True, blank=True)
    prerequisites = models.ManyToManyField(
        "self",
        symmetrical=False,
        related_name="dependents",
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("roadmap", "node_key"), name="unique_roadmap_node_key"),
            models.UniqueConstraint(fields=("roadmap", "position"), name="unique_roadmap_node_position"),
            models.CheckConstraint(
                condition=Q(status__in=("locked", "available", "in_progress", "completed")),
                name="roadmapnode_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="completed", completed_at__isnull=False)
                    | Q(status__in=("locked", "available", "in_progress"), completed_at__isnull=True)
                ),
                name="roadmapnode_completion_timestamp_matches_status",
            ),
        ]
        indexes = [models.Index(fields=("roadmap", "status", "position"))]
        ordering = ("position", "id")

    def __str__(self):
        return f"{self.title} ({self.status})"


class ChallengeAttempt(models.Model):
    user = models.ForeignKey(BotUser, on_delete=models.CASCADE)
    score = models.IntegerField(null=True)
    ai_feedback = models.JSONField(null=True)
    challenge_key = models.CharField(max_length=100, null=True, blank=True)
    date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        unique_together = ("user", "date") 

    def streak_count(self):
        from datetime import timedelta

        dates = (
            ChallengeAttempt.objects.filter(user_id=self.user_id, date__lt=self.date)
            .order_by("-date")
            .values_list("date", flat=True)
        )
        count = 1
        expected_date = self.date - timedelta(days=1)
        for attempt_date in dates.iterator():
            if attempt_date != expected_date:
                break
            count += 1
            expected_date -= timedelta(days=1)
        return count
    
    
    
class SubmissionClaim(models.Model):
    user = models.ForeignKey(BotUser, on_delete=models.CASCADE)
    date = models.DateField()
    claim_token = models.UUIDField(default=uuid.uuid4, editable=False)
    claimed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "date"), name="unique_submission_claim_per_user_date"),
        ]


class DailyChallenge(models.Model):
    user = models.ForeignKey("bot.BotUser", on_delete=models.CASCADE, related_name="daily_challenges")
    roadmap_node = models.ForeignKey(
        "bot.RoadmapNode",
        on_delete=models.SET_NULL,
        related_name="daily_challenges",
        null=True,
        blank=True,
    )
    challenge_key = models.CharField(max_length=255, null=True, blank=True, db_index=True)
    title = models.CharField(max_length=400)
    description = models.TextField(null=True, blank=True)
    hint = models.CharField(max_length=500, null=True, blank=True)
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default="medium")
    failed_submission_count = models.PositiveIntegerField(default=0)
    adaptive_score = models.FloatField(null=True, blank=True)
    adaptive_evaluated_at = models.DateTimeField(null=True, blank=True)

    date = models.DateField(default=timezone.localdate)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "date")
        indexes = [
            models.Index(fields=["user", "date"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(adaptive_score__isnull=True, adaptive_evaluated_at__isnull=True)
                    | Q(adaptive_score__isnull=False, adaptive_evaluated_at__isnull=False)
                ),
                name="dailychallenge_adaptive_eval_complete",
            ),
        ]


class ProcessedSubmissionEvent(models.Model):
    challenge = models.ForeignKey(DailyChallenge, on_delete=models.CASCADE, related_name="submission_events")
    chat_id = models.BigIntegerField()
    message_id = models.BigIntegerField()
    was_successful = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("chat_id", "message_id"),
                name="uniq_telegram_chat_message",
            ),
        ]
        
        
class AIRequestBucket(models.Model):
    """Database-backed fixed-minute request counter shared by all bot workers."""

    telegram_id = models.BigIntegerField()
    window_start = models.DateTimeField()
    request_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("telegram_id", "window_start"), name="unique_ai_request_user_window"),
        ]
        indexes = [
            models.Index(fields=("window_start",), name="bot_ai_bucket_window"),
        ]


class CodeFeedback(models.Model):
    user = models.ForeignKey(BotUser, on_delete=models.CASCADE)
    challenge = models.ForeignKey(DailyChallenge, on_delete=models.CASCADE)
    score = models.FloatField(null=True, blank=True)
    strengths = models.TextField(blank=True)
    weaknesses = models.TextField(blank=True)
    suggestions = models.TextField(blank=True)
    skill_gaps = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class SkillAssessmentRun(models.Model):
    """A user-owned, resumable adaptive skill placement session."""
    STATUS_CHOICES = (("active", "Active"), ("completed", "Completed"), ("cancelled", "Cancelled"))
    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="skill_assessment_runs")
    session_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="active")
    current_question = models.PositiveSmallIntegerField(default=0)
    question_plan = models.JSONField(default=list, blank=True)
    answers = models.JSONField(default=dict, blank=True)
    result_summary = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user",), condition=Q(status="active"), name="unique_active_assess_run"),
            models.CheckConstraint(condition=Q(status__in=("active", "completed", "cancelled")), name="skillassessrun_valid_status"),
        ]
        indexes = [models.Index(fields=("user", "status"), name="bot_assessrun_user_status")]
        ordering = ("-created_at", "-id")


class SkillReviewRun(models.Model):
    """A resumable queue of due spaced-repetition questions for one user."""
    STATUS_CHOICES = (("active", "Active"), ("completed", "Completed"), ("cancelled", "Cancelled"))
    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="skill_review_runs")
    session_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="active")
    current_review = models.PositiveSmallIntegerField(default=0)
    review_plan = models.JSONField(default=list, blank=True)
    answers = models.JSONField(default=dict, blank=True)
    result_summary = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user",), condition=Q(status="active"), name="unique_active_skill_review"),
            models.CheckConstraint(condition=Q(status__in=("active", "completed", "cancelled")), name="skillreviewrun_valid_status"),
        ]
        indexes = [models.Index(fields=("user", "status"), name="bot_skillreview_user_status")]
        ordering = ("-created_at", "-id")


class SkillAssessment(models.Model):
    """One validated observation about a canonical skill in a challenge attempt."""
    SEVERITY_CHOICES = (
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
    )
    SOURCE_CHOICES = (
        ("ai", "AI review"),
        ("local", "Local review"),
        ("assessment", "Placement assessment"),
    )

    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="skill_assessments")
    challenge = models.ForeignKey(DailyChallenge, on_delete=models.CASCADE, related_name="skill_assessments", null=True, blank=True)
    assessment_run = models.ForeignKey("bot.SkillAssessmentRun", on_delete=models.CASCADE, related_name="assessments", null=True, blank=True)
    submission_event = models.ForeignKey(
        ProcessedSubmissionEvent,
        on_delete=models.CASCADE,
        related_name="skill_assessments",
        null=True,
        blank=True,
    )
    skill = models.ForeignKey(LearningSkill, on_delete=models.PROTECT, related_name="assessments")
    severity = models.CharField(max_length=8, choices=SEVERITY_CHOICES)
    confidence = models.FloatField()
    evidence = models.CharField(max_length=500, blank=True)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default="ai")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("user", "challenge", "skill"),
                condition=Q(submission_event__isnull=True, assessment_run__isnull=True, challenge__isnull=False),
                name="unique_legacy_skill_assessment",
            ),
            models.UniqueConstraint(
                fields=("submission_event", "skill"),
                condition=Q(submission_event__isnull=False),
                name="unique_event_skill_assessment",
            ),
            models.UniqueConstraint(fields=("assessment_run", "skill"), condition=Q(assessment_run__isnull=False), name="unique_run_skill_assessment"),
            models.CheckConstraint(condition=Q(assessment_run__isnull=True) | Q(challenge__isnull=True, submission_event__isnull=True), name="skillassessment_run_without_challenge"),
            models.CheckConstraint(condition=Q(confidence__gte=0.0, confidence__lte=1.0), name="skillassessment_confidence_range"),
        ]
        indexes = [
            models.Index(fields=("user", "skill", "-created_at"), name="bot_skillas_user_skill_date"),
            models.Index(fields=("user", "-created_at"), name="bot_skillas_user_date"),
        ]


class UserSkillProgress(models.Model):
    """Aggregated, confidence-weighted mastery estimate for one user and skill."""
    TREND_CHOICES = (
        ("improving", "Improving"),
        ("stable", "Stable"),
        ("declining", "Declining"),
    )

    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="skill_progress")
    skill = models.ForeignKey(LearningSkill, on_delete=models.PROTECT, related_name="user_progress")
    mastery_score = models.FloatField(default=0.5)
    weakness_score = models.FloatField(default=0.0)
    assessment_count = models.PositiveIntegerField(default=0)
    trend = models.CharField(max_length=10, choices=TREND_CHOICES, default="stable")
    last_assessed_at = models.DateTimeField(null=True, blank=True)
    review_interval_days = models.PositiveSmallIntegerField(default=0)
    review_repetitions = models.PositiveSmallIntegerField(default=0)
    review_ease_factor = models.FloatField(default=2.5)
    next_review_at = models.DateTimeField(null=True, blank=True)
    last_reviewed_at = models.DateTimeField(null=True, blank=True)
    last_review_question_id = models.CharField(max_length=100, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "skill"), name="unique_user_skill_progress"),
            models.CheckConstraint(condition=Q(mastery_score__gte=0.0, mastery_score__lte=1.0), name="userskillprogress_mastery_range"),
            models.CheckConstraint(condition=Q(weakness_score__gte=0.0, weakness_score__lte=1.0), name="userskillprogress_weakness_range"),
            models.CheckConstraint(condition=Q(review_ease_factor__gte=1.3, review_ease_factor__lte=3.0), name="userskill_review_ease_range"),
            models.CheckConstraint(condition=Q(review_interval_days__lte=365), name="userskill_review_interval_max"),
        ]
        indexes = [
            models.Index(fields=("user", "weakness_score"), name="bot_userski_user_weakness"),
            models.Index(fields=("user", "next_review_at"), name="bot_userski_user_reviewdue"),
        ]


class StandaloneCodeReview(models.Model):
    """A standalone review report; submitted source code is deliberately not retained."""

    SOURCE_CHOICES = (
        ("ai", "AI review"),
        ("local", "Local fallback"),
    )

    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="standalone_reviews")
    language = models.CharField(max_length=100)
    code_digest = models.CharField(max_length=64)
    score = models.FloatField()
    source = models.CharField(max_length=5, choices=SOURCE_CHOICES, default="ai")
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(score__gte=0.0, score__lte=1.0), name="standalone_review_score_range"),
            models.CheckConstraint(condition=Q(source__in=("ai", "local")), name="standalone_review_valid_source"),
        ]
        indexes = [models.Index(fields=("user", "-created_at"), name="bot_standalone_user_date")]
        ordering = ("-created_at", "-id")


class UserProject(models.Model):
    """A learner-owned snapshot of a curated project template."""

    STATUS_CHOICES = (("active", "Active"), ("completed", "Completed"))

    user = models.ForeignKey(BotUser, on_delete=models.CASCADE, related_name="projects")
    template_key = models.CharField(max_length=80)
    template_version = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=160)
    description = models.TextField()
    language = models.CharField(max_length=100)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="active")
    project_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("user", "status"), name="bot_project_user_status"),
            models.Index(fields=("user", "-created_at", "-id"), name="bot_project_user_created"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("user", "template_key"),
                condition=Q(status="active"),
                name="unique_active_user_project_template",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("active", "completed")),
                name="userproject_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(template_version__gte=1, template_version__lte=32767),
                name="userproject_template_version_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="completed", completed_at__isnull=False)
                    | Q(status="active", completed_at__isnull=True)
                ),
                name="userproject_completion_timestamp_matches_status",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.status})"


class ProjectMilestone(models.Model):
    """An ordered, evidence-backed step in a learner-owned project."""

    STATUS_CHOICES = (
        ("pending", "Pending"),
        ("in_progress", "In progress"),
        ("completed", "Completed"),
    )
    EVIDENCE_TYPE_CHOICES = (
        ("text", "Explanation, code, or test result"),
        ("repository", "Repository or commit link"),
        ("demo", "Live demo link"),
    )

    project = models.ForeignKey(UserProject, on_delete=models.CASCADE, related_name="milestones")
    milestone_key = models.CharField(max_length=80)
    title = models.CharField(max_length=160)
    description = models.TextField()
    deliverable = models.CharField(max_length=500)
    acceptance_criteria = models.JSONField(default=list, blank=True)
    position = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="pending")
    evidence = models.TextField(blank=True)
    evidence_type = models.CharField(max_length=12, choices=EVIDENCE_TYPE_CHOICES, blank=True, default="")
    evidence_guidance = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("position", "id")
        indexes = [
            models.Index(fields=("project", "status", "position"), name="bot_milestone_project_status"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("project", "milestone_key"),
                name="unique_project_milestone_key",
            ),
            models.UniqueConstraint(
                fields=("project", "position"),
                name="unique_project_milestone_position",
            ),
            models.UniqueConstraint(
                fields=("project",),
                condition=Q(status="in_progress"),
                name="unique_in_progress_project_milestone",
            ),
            models.CheckConstraint(
                condition=Q(status__in=("pending", "in_progress", "completed")),
                name="projectmilestone_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="completed", evidence_type__in=("text", "repository", "demo"))
                    | Q(status__in=("pending", "in_progress"), evidence_type="")
                ),
                name="projectmilestone_evidence_type_matches_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="completed", completed_at__isnull=False, evidence__gt="")
                    | Q(
                        status__in=("pending", "in_progress"),
                        completed_at__isnull=True,
                        evidence="",
                    )
                ),
                name="projectmilestone_completion_evidence_matches_status",
            ),
        ]

    def __str__(self):
        return f"{self.title} ({self.status})"

