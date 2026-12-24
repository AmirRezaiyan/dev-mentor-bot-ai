import unittest
from datetime import timedelta
from uuid import UUID, uuid4

from django.db import IntegrityError, transaction
from django.utils import timezone

from tests import support
from bot.models import BotUser, LearningSkill, SkillAssessmentRun, SkillReviewRun, UserSkillProgress
from bot.skill_assessment_bank import QUESTIONS_BY_ID
from bot.services.skill_assessment_service import start_skill_assessment_sync
from bot.services.skill_review_service import (
    _next_review_schedule,
    answer_skill_review_sync,
    cancel_latest_skill_session_sync,
    cancel_skill_review_sync,
    start_skill_review_sync,
)
from bot.skill_taxonomy import SKILL_CATALOG


def _skill(key):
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
    return skill


class SkillReviewServiceTests(unittest.TestCase):
    def setUp(self):
        self.user = BotUser.objects.create(telegram_id=970000000 + uuid4().int % 100000000)
        self.other = BotUser.objects.create(telegram_id=980000000 + uuid4().int % 100000000)

    def _progress(self, key="testing", *, due=True, interval=3, repetitions=0, ease=2.5, mastery=0.6):
        now = timezone.now()
        return UserSkillProgress.objects.create(
            user=self.user,
            skill=_skill(key),
            mastery_score=mastery,
            weakness_score=1 - mastery,
            assessment_count=1,
            review_interval_days=interval,
            review_repetitions=repetitions,
            review_ease_factor=ease,
            next_review_at=now - timedelta(minutes=1) if due else now + timedelta(days=interval),
        )

    def _answer_current(self, session, *, correct=True):
        run = SkillReviewRun.objects.get(session_key=UUID(hex=session["session_key"]))
        item = run.review_plan[run.current_review]
        question = QUESTIONS_BY_ID[item["question_id"]]
        answer = question["correct"]
        if not correct:
            answer = next(key for key in question["options"] if key != question["correct"])
        return answer_skill_review_sync(
            self.user.telegram_id,
            session["session_key"],
            run.current_review,
            answer,
        )

    def test_only_due_supported_skills_are_queued_and_ordered(self):
        earlier = self._progress("testing", interval=3)
        later = self._progress("security", interval=1)
        later.next_review_at = timezone.now() - timedelta(days=2)
        later.save(update_fields=("next_review_at",))
        future = self._progress("oop", due=False)

        session = start_skill_review_sync(self.user.telegram_id)

        self.assertEqual(session["status"], "started")
        self.assertEqual(session["total"], 2)
        run = SkillReviewRun.objects.get(session_key=UUID(hex=session["session_key"]))
        self.assertEqual([item["progress_id"] for item in run.review_plan], [later.pk, earlier.pk])
        self.assertEqual(session["question"]["total"], 2)
        self.assertNotIn(future.pk, [item["progress_id"] for item in run.review_plan])

    def test_no_due_review_returns_next_scheduled_date_without_creating_a_run(self):
        progress = self._progress(due=False, interval=4)
        session = start_skill_review_sync(self.user.telegram_id)
        self.assertEqual(session["status"], "no_due")
        self.assertEqual(session["next_review_at"], progress.next_review_at)
        self.assertEqual(SkillReviewRun.objects.filter(user=self.user).count(), 0)

    def test_user_without_profile_returns_none(self):
        self.assertIsNone(start_skill_review_sync(1234567890123))

    def test_correct_reviews_expand_interval_and_ease_with_repeated_success(self):
        progress = self._progress(interval=3, mastery=0.6)
        first = start_skill_review_sync(self.user.telegram_id)
        first_question_id = first["question"]["question_id"]
        first_result = self._answer_current(first, correct=True)
        self.assertEqual(first_result["status"], "completed")

        progress.refresh_from_db()
        self.assertEqual(progress.review_interval_days, 8)
        self.assertEqual(progress.review_repetitions, 1)
        self.assertAlmostEqual(progress.review_ease_factor, 2.6)
        self.assertEqual(progress.next_review_at, progress.last_reviewed_at + timedelta(days=8))
        self.assertEqual(progress.last_review_question_id, first_question_id)

        progress.next_review_at = timezone.now() - timedelta(seconds=1)
        progress.save(update_fields=("next_review_at",))
        second = start_skill_review_sync(self.user.telegram_id)
        self.assertNotEqual(second["question"]["question_id"], first_question_id)
        second_result = self._answer_current(second, correct=True)
        self.assertEqual(second_result["status"], "completed")
        self.assertEqual(len(second_result["summary"]["reviews"]), 1)
        progress.refresh_from_db()
        self.assertEqual(progress.review_interval_days, 22)
        self.assertEqual(progress.review_repetitions, 2)
        self.assertAlmostEqual(progress.review_ease_factor, 2.7)

        progress.next_review_at = timezone.now() - timedelta(seconds=1)
        progress.save(update_fields=("next_review_at",))
        third = start_skill_review_sync(self.user.telegram_id)
        third_result = self._answer_current(third, correct=True)
        self.assertEqual(third_result["status"], "completed")
        self.assertEqual(len(third_result["summary"]["reviews"]), 1)
        progress.refresh_from_db()
        self.assertEqual(progress.review_interval_days, 62)
        self.assertEqual(progress.review_repetitions, 3)
        self.assertAlmostEqual(progress.review_ease_factor, 2.8)

    def test_incorrect_answer_resets_repetitions_and_schedules_next_day(self):
        progress = self._progress(interval=8, repetitions=4, ease=2.5)
        session = start_skill_review_sync(self.user.telegram_id)
        result = self._answer_current(session, correct=False)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["summary"]["correct"], 0)

        progress.refresh_from_db()
        self.assertEqual(progress.review_interval_days, 1)
        self.assertEqual(progress.review_repetitions, 0)
        self.assertAlmostEqual(progress.review_ease_factor, 2.18)
        self.assertEqual(progress.next_review_at, progress.last_reviewed_at + timedelta(days=1))

    def test_active_session_is_resumed_after_restart_instead_of_duplicated(self):
        self._progress()
        first = start_skill_review_sync(self.user.telegram_id)
        resumed = start_skill_review_sync(self.user.telegram_id)
        self.assertEqual(resumed["status"], "resumed")
        self.assertEqual(resumed["session_key"], first["session_key"])
        self.assertEqual(SkillReviewRun.objects.filter(user=self.user, status="active").count(), 1)

    def test_invalid_and_cross_user_callbacks_do_not_change_schedule(self):
        progress = self._progress()
        session = start_skill_review_sync(self.user.telegram_id)
        invalid = answer_skill_review_sync(self.user.telegram_id, session["session_key"], 0, "x")
        foreign = answer_skill_review_sync(self.other.telegram_id, session["session_key"], 0, "a")
        self.assertEqual(invalid["status"], "invalid")
        self.assertEqual(foreign["status"], "not_found")
        progress.refresh_from_db()
        self.assertEqual(progress.review_repetitions, 0)
        self.assertIsNone(progress.last_reviewed_at)
        run = SkillReviewRun.objects.get(session_key=UUID(hex=session["session_key"]))
        self.assertEqual(run.current_review, 0)
        self.assertEqual(run.answers, {})

    def test_stale_callback_and_duplicate_completion_are_idempotent(self):
        progress = self._progress()
        session = start_skill_review_sync(self.user.telegram_id)
        run = SkillReviewRun.objects.get(session_key=UUID(hex=session["session_key"]))
        question = QUESTIONS_BY_ID[run.review_plan[0]["question_id"]]
        result = answer_skill_review_sync(self.user.telegram_id, session["session_key"], 0, question["correct"])
        self.assertEqual(result["status"], "completed")
        stale = answer_skill_review_sync(self.user.telegram_id, session["session_key"], 0, question["correct"])
        self.assertEqual(stale["status"], "already_completed")
        progress.refresh_from_db()
        self.assertEqual(progress.review_repetitions, 1)
        self.assertEqual(SkillReviewRun.objects.filter(session_key=UUID(hex=session["session_key"])).count(), 1)

    def test_stale_index_does_not_apply_another_review(self):
        self._progress("testing")
        self._progress("security")
        session = start_skill_review_sync(self.user.telegram_id)
        first = self._answer_current(session)
        self.assertEqual(first["status"], "next")
        second = self._answer_current(session)
        self.assertEqual(second["status"], "completed")
        self.assertEqual(len(second["summary"]["reviews"]), 2)
        self.assertEqual(second["summary"]["correct"], 2)
        stale = answer_skill_review_sync(self.user.telegram_id, session["session_key"], 0, "a")
        self.assertEqual(stale["status"], "already_completed")
        run = SkillReviewRun.objects.get(session_key=UUID(hex=session["session_key"]))
        self.assertEqual(run.current_review, 2)
        self.assertEqual(len(run.answers), 2)
        self.assertEqual(run.result_summary, second["summary"])

    def test_cancel_is_scoped_to_session_owner(self):
        self._progress()
        session = start_skill_review_sync(self.user.telegram_id)
        self.assertFalse(cancel_skill_review_sync(self.other.telegram_id, session["session_key"]))
        self.assertTrue(cancel_skill_review_sync(self.user.telegram_id, session["session_key"]))
        run = SkillReviewRun.objects.get(session_key=UUID(hex=session["session_key"]))
        self.assertEqual(run.status, "cancelled")

    def test_generic_cancel_targets_only_the_most_recent_active_skill_session(self):
        assessment = start_skill_assessment_sync(self.user.telegram_id)
        assessment_run = SkillAssessmentRun.objects.get(session_key=UUID(hex=assessment["session_key"]))
        self._progress("testing")
        review = start_skill_review_sync(self.user.telegram_id)
        review_run = SkillReviewRun.objects.get(session_key=UUID(hex=review["session_key"]))
        SkillReviewRun.objects.filter(pk=review_run.pk).update(
            created_at=assessment_run.created_at + timedelta(seconds=1)
        )

        cancelled = cancel_latest_skill_session_sync(self.user.telegram_id)

        self.assertEqual(cancelled, "review")
        self.assertEqual(
            SkillReviewRun.objects.get(session_key=UUID(hex=review["session_key"])).status,
            "cancelled",
        )
        self.assertEqual(
            SkillAssessmentRun.objects.get(session_key=UUID(hex=assessment["session_key"])).status,
            "active",
        )

    def test_generic_cancel_falls_back_to_assessment_when_it_is_newer(self):
        self._progress("testing")
        review = start_skill_review_sync(self.user.telegram_id)
        review_run = SkillReviewRun.objects.get(session_key=UUID(hex=review["session_key"]))
        assessment = start_skill_assessment_sync(self.user.telegram_id)
        assessment_run = SkillAssessmentRun.objects.get(session_key=UUID(hex=assessment["session_key"]))
        SkillAssessmentRun.objects.filter(pk=assessment_run.pk).update(
            created_at=review_run.created_at + timedelta(seconds=1)
        )

        cancelled = cancel_latest_skill_session_sync(self.user.telegram_id)

        self.assertEqual(cancelled, "assessment")
        self.assertEqual(
            SkillAssessmentRun.objects.get(session_key=UUID(hex=assessment["session_key"])).status,
            "cancelled",
        )
        self.assertEqual(
            SkillReviewRun.objects.get(session_key=UUID(hex=review["session_key"])).status,
            "active",
        )

    def test_database_rejects_review_interval_above_one_year(self):
        progress = self._progress(interval=365)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                UserSkillProgress.objects.filter(pk=progress.pk).update(review_interval_days=366)

    def test_review_interval_and_ease_factor_are_bounded(self):
        progress = self._progress(interval=365, repetitions=20, ease=3.0)
        _next_review_schedule(progress, correct=True, now=timezone.now())
        self.assertEqual(progress.review_interval_days, 365)
        self.assertEqual(progress.review_ease_factor, 3.0)

        progress.review_ease_factor = 1.3
        _next_review_schedule(progress, correct=False, now=timezone.now())
        self.assertEqual(progress.review_interval_days, 1)
        self.assertEqual(progress.review_repetitions, 0)
        self.assertEqual(progress.review_ease_factor, 1.3)


if __name__ == "__main__":
    unittest.main()
