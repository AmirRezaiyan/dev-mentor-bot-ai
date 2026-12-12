from unittest import TestCase
from uuid import uuid4

from tests import support
from bot.models import BotUser, DailyChallenge, LearningSkill, SkillAssessment, UserSkillProgress
from bot.services.skill_progress_service import record_skill_assessments_sync, get_priority_skill_gaps_sync


class SkillProgressServiceTests(TestCase):
    def setUp(self):
        self.user = BotUser.objects.create(telegram_id=900000 + int(uuid4().hex[:6], 16))
        self.challenge = DailyChallenge.objects.create(
            user=self.user, title="Test challenge", description="Test", challenge_key=f"test-{uuid4().hex}",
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
        self.assertEqual(progress.assessment_count, 1)
        self.assertAlmostEqual(progress.mastery_score, 0.28)
        self.assertAlmostEqual(progress.weakness_score, 0.72)

    def test_same_challenge_assessment_is_idempotent(self):
        gaps = [{"skill": "error_handling", "severity": "medium", "confidence": 0.8, "evidence": "Missing handling"}]
        self.assertEqual(record_skill_assessments_sync(self.user.pk, self.challenge.pk, gaps), 1)
        self.assertEqual(record_skill_assessments_sync(self.user.pk, self.challenge.pk, gaps), 0)
        self.assertEqual(SkillAssessment.objects.filter(user=self.user).count(), 1)
        self.assertEqual(UserSkillProgress.objects.get(user=self.user).assessment_count, 1)

    def test_priority_query_returns_only_observed_weak_skills(self):
        record_skill_assessments_sync(self.user.pk, self.challenge.pk, [
            {"skill": "testing", "severity": "high", "confidence": 1.0, "evidence": "No tests"},
        ])
        priorities = get_priority_skill_gaps_sync(self.user.pk)
        self.assertEqual([item.skill.key for item in priorities], ["testing"])


