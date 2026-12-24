from datetime import timedelta
from unittest import TestCase
from uuid import uuid4

from django.utils import timezone

from tests import support
from bot.models import (
    BotUser,
    DailyChallenge,
    LearningSkill,
    ProcessedSubmissionEvent,
    SkillAssessment,
    SkillReviewRun,
    UserSkillProgress,
)
from bot.services.skill_progress_service import (
    get_priority_skill_gaps_sync,
    record_skill_assessments_sync,
)
from bot.services.skill_review_service import (
    answer_skill_review_sync,
    start_skill_review_sync,
)
from bot.skill_assessment_bank import QUESTIONS_BY_ID
from bot.skill_taxonomy import SKILL_CATALOG


class SkillProgressServiceTests(TestCase):
    def setUp(self):
        self.user = BotUser.objects.create(telegram_id=900000 + int(uuid4().hex[:6], 16))
        self.challenge = DailyChallenge.objects.create(
            user=self.user, title="Test challenge", description="Test", challenge_key=f"test-{uuid4().hex}",
        )

    def _event(self, message_id: int, *, was_successful: bool = False):
        return ProcessedSubmissionEvent.objects.create(
            challenge=self.challenge,
            chat_id=self.user.telegram_id,
            message_id=message_id,
            was_successful=was_successful,
        )

    def test_assessments_create_canonical_skill_and_aggregate(self):
        count = record_skill_assessments_sync(self.user.pk, self.challenge.pk, [
            {"skill": "testing", "severity": "high", "confidence": 0.9, "evidence": "No edge tests"},
        ])
        self.assertEqual(count, 1)
        skill = LearningSkill.objects.get(key="testing")
        assessment = SkillAssessment.objects.get(user=self.user, challenge=self.challenge, skill=skill)
        progress = UserSkillProgress.objects.get(user=self.user, skill=skill)
        self.assertEqual(assessment.evidence, "No edge tests")
        self.assertIsNone(assessment.submission_event_id)
        self.assertEqual(progress.assessment_count, 1)
        self.assertAlmostEqual(progress.mastery_score, 0.28)
        self.assertAlmostEqual(progress.weakness_score, 0.72)

    def test_same_legacy_challenge_assessment_is_idempotent(self):
        gaps = [{"skill": "error_handling", "severity": "medium", "confidence": 0.8, "evidence": "Missing handling"}]
        self.assertEqual(record_skill_assessments_sync(self.user.pk, self.challenge.pk, gaps), 1)
        self.assertEqual(record_skill_assessments_sync(self.user.pk, self.challenge.pk, gaps), 0)
        self.assertEqual(SkillAssessment.objects.filter(user=self.user).count(), 1)
        self.assertEqual(UserSkillProgress.objects.get(user=self.user).assessment_count, 1)

    def test_each_submission_event_updates_progress_and_duplicate_event_is_ignored(self):
        first_event = self._event(1)
        second_event = self._event(2, was_successful=True)
        first_gap = [{
            "skill": "testing",
            "severity": "high",
            "confidence": 0.9,
            "evidence": "The first attempt omitted edge-case tests",
        }]
        improved_gap = [{
            "skill": "testing",
            "severity": "low",
            "confidence": 0.9,
            "evidence": "The next attempt added meaningful tests",
        }]

        self.assertEqual(record_skill_assessments_sync(
            self.user.pk, self.challenge.pk, first_gap, submission_event_id=first_event.pk
        ), 1)
        progress = UserSkillProgress.objects.get(user=self.user, skill__key="testing")
        first_mastery = progress.mastery_score
        self.assertAlmostEqual(first_mastery, 0.28)

        self.assertEqual(record_skill_assessments_sync(
            self.user.pk, self.challenge.pk, improved_gap, submission_event_id=second_event.pk
        ), 1)
        progress.refresh_from_db()
        self.assertEqual(progress.assessment_count, 2)
        self.assertGreater(progress.mastery_score, first_mastery)
        self.assertEqual(
            SkillAssessment.objects.filter(user=self.user, challenge=self.challenge).count(),
            2,
        )

        self.assertEqual(record_skill_assessments_sync(
            self.user.pk, self.challenge.pk, first_gap, submission_event_id=second_event.pk
        ), 0)
        progress.refresh_from_db()
        self.assertEqual(progress.assessment_count, 2)

    def test_event_cannot_be_attached_to_another_users_challenge(self):
        other_user = BotUser.objects.create(telegram_id=900000 + int(uuid4().hex[:6], 16))
        other_challenge = DailyChallenge.objects.create(
            user=other_user, title="Other challenge", challenge_key=f"other-{uuid4().hex}",
        )
        other_event = ProcessedSubmissionEvent.objects.create(
            challenge=other_challenge,
            chat_id=other_user.telegram_id,
            message_id=3,
            was_successful=False,
        )

        with self.assertRaisesRegex(ValueError, "does not belong"):
            record_skill_assessments_sync(
                self.user.pk,
                self.challenge.pk,
                [{"skill": "testing", "severity": "high", "confidence": 0.9, "evidence": "No tests"}],
                submission_event_id=other_event.pk,
            )

    def test_priority_query_returns_only_observed_weak_skills(self):
        record_skill_assessments_sync(self.user.pk, self.challenge.pk, [
            {"skill": "testing", "severity": "high", "confidence": 1.0, "evidence": "No tests"},
        ])
        priorities = get_priority_skill_gaps_sync(self.user.pk)
        self.assertEqual([item.skill.key for item in priorities], ["testing"])


    def test_malformed_skill_observations_are_ignored_safely(self):
        gaps = [
            None,
            {"skill": ["testing"], "severity": "high", "confidence": 0.9},
            {"skill": "testing", "severity": ["high"], "confidence": 0.9},
            {"skill": "testing", "severity": "high", "confidence": True},
            {"skill": "testing", "severity": "high", "confidence": float("inf")},
            {"skill": "testing", "severity": "high", "confidence": 10**1000},
            {"skill": "testing", "severity": "high", "confidence": 0.9, "evidence": {}},
            {"skill": "testing", "severity": "high", "confidence": 0.9, "evidence": "Valid evidence"},
        ]
        created = record_skill_assessments_sync(
            self.user.pk, self.challenge.pk, gaps, source=["invalid-source"]
        )
        self.assertEqual(created, 1)
        assessment = SkillAssessment.objects.get(user=self.user, skill__key="testing")
        self.assertEqual(assessment.source, "ai")
        self.assertEqual(assessment.evidence, "Valid evidence")
        self.assertAlmostEqual(assessment.confidence, 0.9)

    def test_non_list_skill_gap_payload_is_ignored(self):
        self.assertEqual(record_skill_assessments_sync(self.user.pk, self.challenge.pk, None), 0)
        self.assertEqual(SkillAssessment.objects.filter(user=self.user).count(), 0)

    def test_new_skill_evidence_initializes_and_resets_spaced_review_schedule(self):
        from datetime import timedelta
        from django.utils import timezone
        gaps = [{"skill": "testing", "severity": "high", "confidence": 0.9, "evidence": "Needs practice"}]
        record_skill_assessments_sync(self.user.pk, self.challenge.pk, gaps)
        progress = UserSkillProgress.objects.get(user=self.user, skill__key="testing")
        self.assertEqual(progress.review_interval_days, 1)
        self.assertEqual(progress.review_repetitions, 0)
        self.assertAlmostEqual(progress.review_ease_factor, 2.5)
        self.assertGreater(progress.next_review_at, timezone.now())

        event = self._event(20, was_successful=True)
        improved = [{"skill": "testing", "severity": "low", "confidence": 0.9, "evidence": "Improved evidence"}]
        before = timezone.now()
        record_skill_assessments_sync(self.user.pk, self.challenge.pk, improved, submission_event_id=event.pk)
        progress.refresh_from_db()
        # The newest observation is low severity, but the aggregated history
        # still indicates moderate weakness, so the first review remains 3 days away.
        self.assertAlmostEqual(progress.weakness_score, 0.4725)
        self.assertEqual(progress.review_interval_days, 3)
        self.assertEqual(progress.review_repetitions, 0)
        self.assertAlmostEqual(progress.review_ease_factor, 2.5)
        self.assertGreaterEqual(progress.next_review_at, before + timedelta(days=3))

    def test_initial_review_interval_uses_aggregate_weakness_boundaries(self):
        from bot.services.skill_progress_service import _initial_review_interval
        cases = (
            (0.80, 1),
            (0.55, 1),
            (0.5499, 3),
            (0.25, 3),
            (0.2499, 6),
            (0.0, 6),
        )
        for weakness, expected_days in cases:
            with self.subTest(weakness=weakness):
                self.assertEqual(_initial_review_interval(weakness), expected_days)

    def _create_due_review_skill(self, key: str):
        definition = SKILL_CATALOG[key]
        skill, _ = LearningSkill.objects.get_or_create(
            key=key,
            defaults={
                "name": definition.name,
                "description": "",
                "category": definition.category,
                "aliases": list(definition.aliases),
            },
        )
        return UserSkillProgress.objects.create(
            user=self.user,
            skill=skill,
            mastery_score=0.5,
            weakness_score=0.5,
            assessment_count=1,
            review_interval_days=1,
            next_review_at=timezone.now() - timedelta(minutes=1),
        )

    def test_new_evidence_cancels_active_review_when_skill_is_still_pending(self):
        self._create_due_review_skill("testing")
        session = start_skill_review_sync(self.user.telegram_id)
        run = SkillReviewRun.objects.get(session_key=session["session_key"])

        created = record_skill_assessments_sync(self.user.pk, self.challenge.pk, [{
            "skill": "testing", "severity": "medium", "confidence": 0.8, "evidence": "Fresh diagnostic result",
        }])

        self.assertEqual(created, 1)
        run.refresh_from_db()
        self.assertEqual(run.status, "cancelled")

    def test_new_evidence_does_not_cancel_review_for_skill_already_answered(self):
        self._create_due_review_skill("testing")
        self._create_due_review_skill("oop")
        session = start_skill_review_sync(self.user.telegram_id)
        run = SkillReviewRun.objects.get(session_key=session["session_key"])
        first_plan_item = run.review_plan[0]
        question = QUESTIONS_BY_ID[first_plan_item["question_id"]]
        answer = answer_skill_review_sync(
            self.user.telegram_id,
            session["session_key"],
            0,
            question["correct"],
        )
        self.assertEqual(answer["status"], "next")

        skill_key = first_plan_item["skill_key"]
        created = record_skill_assessments_sync(self.user.pk, self.challenge.pk, [{
            "skill": skill_key, "severity": "medium", "confidence": 0.8, "evidence": "Fresh result after review",
        }])

        self.assertEqual(created, 1)
        run.refresh_from_db()
        self.assertEqual(run.status, "active")
        self.assertEqual(run.current_review, 1)


if __name__ == "__main__":
    import unittest
    unittest.main()
