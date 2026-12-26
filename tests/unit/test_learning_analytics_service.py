import unittest
from datetime import datetime, time, timedelta
from uuid import uuid4
from uuid import uuid4

from django.utils import timezone

from tests import support
from bot.models import (
    BotUser,
    ChallengeAttempt,
    CodeFeedback,
    DailyChallenge,
    LearningRoadmap,
    LearningSkill,
    ProcessedSubmissionEvent,
    ProjectMilestone,
    RoadmapNode,
    SkillAssessment,
    StandaloneCodeReview,
    UserProject,
    UserSkillProgress,
)
from bot.skill_assessment_bank import SKILL_KEYS
from bot.services.learning_analytics_service import get_learning_analytics_sync


class LearningAnalyticsServiceTests(unittest.TestCase):
    def setUp(self):
        self.user = BotUser.objects.create(telegram_id=810000000 + uuid4().int % 100000000, primary_language="Python")
        self.other_user = BotUser.objects.create(telegram_id=820000000 + uuid4().int % 100000000, primary_language="Python")
        self.today = timezone.localdate()
        self.now = timezone.make_aware(datetime.combine(self.today, time(12, 0)))

    def _at(self, days_ago, hour=12):
        return timezone.make_aware(
            datetime.combine(self.today - timedelta(days=days_ago), time(hour, 0))
        )

    def _challenge(self, user, days_ago):
        day = self.today - timedelta(days=days_ago)
        challenge, _ = DailyChallenge.objects.get_or_create(
            user=user,
            date=day,
            defaults={
                "title": f"Challenge {user.pk}-{days_ago}",
                "difficulty": "medium",
            },
        )
        return challenge

    def _event(self, user, days_ago, message_id, successful):
        challenge = self._challenge(user, days_ago)
        event = ProcessedSubmissionEvent.objects.create(
            challenge=challenge,
            chat_id=user.telegram_id,
            message_id=message_id,
            was_successful=successful,
        )
        ProcessedSubmissionEvent.objects.filter(pk=event.pk).update(
            created_at=self._at(days_ago)
        )
        return event

    def test_aggregates_learning_activity_and_progress_for_only_the_requested_user(self):
        ChallengeAttempt.objects.create(user=self.user, date=self.today, challenge_key="today")
        ChallengeAttempt.objects.create(
            user=self.user,
            date=self.today - timedelta(days=1),
            challenge_key="yesterday",
        )
        ChallengeAttempt.objects.create(
            user=self.user,
            date=self.today - timedelta(days=8),
            challenge_key="previous-week",
        )
        ChallengeAttempt.objects.create(
            user=self.user,
            date=self.today - timedelta(days=31),
            challenge_key="older",
        )
        ChallengeAttempt.objects.create(user=self.other_user, date=self.today, challenge_key="other")

        self._event(self.user, 0, 1, True)
        self._event(self.user, 2, 2, False)
        self._event(self.user, 0, 5, False)
        self._event(self.user, 31, 3, True)
        self._event(self.other_user, 0, 4, True)
        feedback_challenge = self._challenge(self.user, 12)
        feedback = CodeFeedback.objects.create(
            user=self.user,
            challenge=feedback_challenge,
            score=0.8,
            strengths="Clear structure",
        )
        CodeFeedback.objects.filter(pk=feedback.pk).update(created_at=self._at(12))
        standalone = StandaloneCodeReview.objects.create(
            user=self.user,
            language="Python",
            code_digest="a" * 64,
            score=0.8,
            source="local",
            result={"summary": "Reviewed"},
        )
        StandaloneCodeReview.objects.filter(pk=standalone.pk).update(created_at=self._at(10))

        first_skill, _ = LearningSkill.objects.get_or_create(
            key=SKILL_KEYS[0],
            defaults={"name": "<Python fundamentals>", "category": "fundamentals"},
        )
        LearningSkill.objects.filter(pk=first_skill.pk).update(name="<Python fundamentals>")
        first_skill.refresh_from_db()
        second_skill, _ = LearningSkill.objects.get_or_create(
            key=SKILL_KEYS[1],
            defaults={"name": "OOP", "category": "programming"},
        )
        LearningSkill.objects.filter(pk=second_skill.pk).update(name="OOP")
        second_skill.refresh_from_db()
        UserSkillProgress.objects.create(
            user=self.user,
            skill=first_skill,
            mastery_score=0.8,
            weakness_score=0.2,
            assessment_count=4,
            trend="improving",
            next_review_at=self.now - timedelta(days=1),
            last_reviewed_at=self._at(4),
        )
        UserSkillProgress.objects.create(
            user=self.user,
            skill=second_skill,
            mastery_score=0.4,
            weakness_score=0.6,
            assessment_count=2,
            trend="declining",
            next_review_at=self.now + timedelta(days=2),
        )
        UserSkillProgress.objects.create(
            user=self.other_user,
            skill=LearningSkill.objects.get_or_create(
                key="other_skill",
                defaults={"name": "Other", "category": "other"},
            )[0],
            mastery_score=0.0,
            weakness_score=1.0,
            assessment_count=1,
            trend="declining",
            next_review_at=self.now - timedelta(days=1),
        )
        SkillAssessment.objects.create(
            user=self.user,
            skill=first_skill,
            severity="low",
            confidence=0.8,
            evidence="placement result",
            source="assessment",
        )
        assessment = SkillAssessment.objects.create(
            user=self.user,
            skill=second_skill,
            severity="high",
            confidence=0.8,
            evidence="review evidence",
            source="ai",
        )
        SkillAssessment.objects.filter(pk=assessment.pk).update(created_at=self._at(3))
        other_assessment = SkillAssessment.objects.create(
            user=self.other_user,
            skill=second_skill,
            severity="high",
            confidence=0.8,
            evidence="other user's evidence",
        )
        SkillAssessment.objects.filter(pk=other_assessment.pk).update(created_at=self._at(0))

        roadmap = LearningRoadmap.objects.create(
            user=self.user,
            target_role="<Backend engineer>",
            template_key="backend",
            template_version=1,
            status="active",
        )
        RoadmapNode.objects.create(
            roadmap=roadmap,
            node_key="completed",
            title="Completed node",
            position=1,
            status="completed",
            completed_at=self._at(5),
        )
        RoadmapNode.objects.create(
            roadmap=roadmap,
            node_key="current",
            title="Current node",
            position=2,
            status="in_progress",
        )
        other_roadmap = LearningRoadmap.objects.create(
            user=self.other_user,
            target_role="Other",
            template_key="other",
            template_version=1,
            status="active",
        )
        RoadmapNode.objects.create(
            roadmap=other_roadmap,
            node_key="other",
            title="Other node",
            position=1,
            status="completed",
            completed_at=self._at(0),
        )

        project = UserProject.objects.create(
            user=self.user,
            template_key="task_api",
            template_version=1,
            title="Task API",
            description="Build an API",
            language="Python",
            status="active",
        )
        ProjectMilestone.objects.create(
            project=project,
            milestone_key="done",
            title="Completed milestone",
            description="Completed",
            deliverable="A deliverable",
            position=1,
            status="completed",
            evidence="A detailed explanation of the implementation and tests.",
            evidence_type="text",
            completed_at=self._at(6),
        )
        ProjectMilestone.objects.create(
            project=project,
            milestone_key="current",
            title="Current milestone",
            description="In progress",
            deliverable="A deliverable",
            position=2,
            status="in_progress",
        )
        other_project = UserProject.objects.create(
            user=self.other_user,
            template_key="other_project",
            template_version=1,
            title="Other project",
            description="Other",
            language="Python",
        )
        ProjectMilestone.objects.create(
            project=other_project,
            milestone_key="other",
            title="Other milestone",
            description="Other",
            deliverable="Other",
            position=1,
            status="completed",
            evidence="An unrelated completed milestone.",
            evidence_type="text",
            completed_at=self._at(0),
        )

        report = get_learning_analytics_sync(self.user.telegram_id, now=self.now)

        self.assertEqual(report["activity"], {"active_days_7": 7, "active_days_30": 10})
        self.assertEqual(report["challenges"]["completed_7"], 2)
        self.assertEqual(report["challenges"]["completed_30"], 3)
        self.assertEqual(report["challenges"]["completed_previous_7"], 1)
        self.assertEqual(report["challenges"]["change_7"], 1)
        self.assertEqual(report["challenges"]["lifetime_completed"], 4)
        self.assertEqual(report["submissions"]["attempts_7"], 3)
        self.assertEqual(report["submissions"]["attempts_30"], 3)
        self.assertEqual(report["submissions"]["accepted_30"], 1)
        self.assertEqual(report["submissions"]["rejected_30"], 2)
        self.assertEqual(report["submissions"]["acceptance_rate_30"], 33.3)
        self.assertEqual(report["skills"]["evaluated"], 2)
        self.assertEqual(report["skills"]["average_mastery_percent"], 60.0)
        self.assertEqual(report["skills"]["improving"], 1)
        self.assertEqual(report["skills"]["declining"], 1)
        self.assertEqual(report["skills"]["needs_practice"], 1)
        self.assertEqual(report["skills"]["assessments_30"], 2)
        self.assertEqual(report["skills"]["reviews_due"], 1)
        self.assertEqual(report["skills"]["strongest"]["mastery_percent"], 80.0)
        self.assertEqual(report["skills"]["priority"]["name"], "OOP")
        self.assertTrue(report["roadmap"]["active"])
        self.assertEqual(report["roadmap"]["completion_percent"], 50)
        self.assertEqual(report["roadmap"]["in_progress_nodes"], 1)
        self.assertEqual(report["projects"]["active_count"], 1)
        self.assertEqual(report["projects"]["milestones_total"], 2)
        self.assertEqual(report["projects"]["milestones_completed"], 1)
        self.assertEqual(report["projects"]["completion_percent"], 50)

    def test_empty_learning_history_returns_zeroes_and_no_fake_percentages(self):
        report = get_learning_analytics_sync(self.user.telegram_id, now=self.now)

        self.assertEqual(report["activity"]["active_days_7"], 0)
        self.assertEqual(report["activity"]["active_days_30"], 0)
        self.assertEqual(report["challenges"]["completed_30"], 0)
        self.assertEqual(report["submissions"]["attempts_30"], 0)
        self.assertIsNone(report["submissions"]["acceptance_rate_30"])
        self.assertEqual(report["skills"]["evaluated"], 0)
        self.assertIsNone(report["skills"]["average_mastery_percent"])
        self.assertIsNone(report["skills"]["strongest"])
        self.assertIsNone(report["skills"]["priority"])
        self.assertEqual(report["skills"]["reviews_due"], 0)
        self.assertFalse(report["roadmap"]["active"])
        self.assertEqual(report["projects"]["active_count"], 0)
        self.assertEqual(report["projects"]["completion_percent"], 0)

    def test_missing_user_returns_none(self):
        self.assertIsNone(get_learning_analytics_sync(999999, now=self.now))

    def test_activity_window_excludes_future_and_out_of_range_events(self):
        ChallengeAttempt.objects.create(
            user=self.user,
            date=self.today - timedelta(days=30),
            challenge_key="outside-window",
        )
        ChallengeAttempt.objects.create(
            user=self.user,
            date=self.today + timedelta(days=1),
            challenge_key="future",
        )
        self._event(self.user, 30, 20, True)

        report = get_learning_analytics_sync(self.user.telegram_id, now=self.now)

        self.assertEqual(report["activity"]["active_days_30"], 0)
        self.assertEqual(report["challenges"]["completed_30"], 0)
        self.assertEqual(report["submissions"]["attempts_30"], 0)
