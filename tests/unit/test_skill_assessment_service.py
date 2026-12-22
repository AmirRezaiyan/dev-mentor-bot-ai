import unittest
from uuid import UUID, uuid4
from django.db import IntegrityError, transaction

from tests import support
from bot.models import BotUser, SkillAssessment, SkillAssessmentRun, UserSkillProgress
from bot.skill_assessment_bank import QUESTIONS
from bot.services.skill_assessment_service import (
    _compare_and_set_run,
    answer_skill_assessment_sync,
    cancel_active_skill_assessment_sync,
    cancel_skill_assessment_sync,
    start_skill_assessment_sync,
)


class SkillAssessmentServiceTests(unittest.TestCase):
    def setUp(self):
        self.user = BotUser.objects.create(telegram_id=940000000 + uuid4().int % 100000000)
        self.other = BotUser.objects.create(telegram_id=950000000 + uuid4().int % 100000000)

    def test_assessment_persists_skill_observations_and_updates_priority_data(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        key = UUID(hex=session["session_key"])
        result = None
        for index, question in enumerate(QUESTIONS):
            result = answer_skill_assessment_sync(
                self.user.telegram_id, key.hex, index, question["correct"]
            )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["summary"]["correct"], len(QUESTIONS))
        observations = SkillAssessment.objects.filter(assessment_run__session_key=key)
        self.assertEqual(observations.count(), len(QUESTIONS))
        self.assertTrue(all(item.source == "assessment" and item.challenge_id is None for item in observations))
        self.assertEqual(UserSkillProgress.objects.filter(user=self.user).count(), len(QUESTIONS))
        run = SkillAssessmentRun.objects.get(session_key=key)
        self.assertEqual(run.status, "completed")

    def test_incorrect_answers_create_actionable_skill_gaps(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        key = session["session_key"]
        result = None
        for index, question in enumerate(QUESTIONS):
            answer = "a" if question["correct"] != "a" else "b"
            result = answer_skill_assessment_sync(self.user.telegram_id, key, index, answer)
        self.assertEqual(result["status"], "completed")
        progress = UserSkillProgress.objects.get(user=self.user, skill__key="data_structures")
        self.assertGreater(progress.weakness_score, 0.5)
        self.assertEqual(result["summary"]["correct"], 0)

    def test_stale_answers_and_cross_user_callbacks_are_rejected(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        key = session["session_key"]
        first = answer_skill_assessment_sync(self.user.telegram_id, key, 0, QUESTIONS[0]["correct"])
        self.assertEqual(first["status"], "next")
        stale = answer_skill_assessment_sync(self.user.telegram_id, key, 0, QUESTIONS[0]["correct"])
        self.assertEqual(stale["status"], "stale")
        foreign = answer_skill_assessment_sync(self.other.telegram_id, key, 1, QUESTIONS[1]["correct"])
        self.assertEqual(foreign["status"], "not_found")
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=key))
        self.assertEqual(run.current_question, 1)
        self.assertEqual(len(run.answers), 1)

    def test_new_session_cancels_the_previous_active_session(self):
        first = start_skill_assessment_sync(self.user.telegram_id)
        second = start_skill_assessment_sync(self.user.telegram_id)
        self.assertEqual(SkillAssessmentRun.objects.get(session_key=UUID(hex=first["session_key"])).status, "cancelled")
        self.assertEqual(SkillAssessmentRun.objects.get(session_key=UUID(hex=second["session_key"])).status, "active")
        self.assertEqual(SkillAssessmentRun.objects.filter(user=self.user, status="active").count(), 1)

    def test_cancel_is_scoped_to_the_owner(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        self.assertFalse(cancel_skill_assessment_sync(self.other.telegram_id, session["session_key"]))
        self.assertTrue(cancel_skill_assessment_sync(self.user.telegram_id, session["session_key"]))


    def test_database_enforces_one_active_assessment_per_user(self):
        start_skill_assessment_sync(self.user.telegram_id)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SkillAssessmentRun.objects.create(user=self.user, status="active")

    def test_completed_run_does_not_apply_final_answer_twice(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        key = session["session_key"]
        final_result = None
        for index, question in enumerate(QUESTIONS):
            final_result = answer_skill_assessment_sync(
                self.user.telegram_id, key, index, question["correct"]
            )
        self.assertEqual(final_result["status"], "completed")
        repeated = answer_skill_assessment_sync(
            self.user.telegram_id,
            key,
            len(QUESTIONS) - 1,
            QUESTIONS[-1]["correct"],
        )
        self.assertEqual(repeated["status"], "already_completed")
        self.assertEqual(
            SkillAssessment.objects.filter(assessment_run__session_key=UUID(hex=key)).count(),
            len(QUESTIONS),
        )
        self.assertTrue(repeated["summary"]["skills"][0]["explanation"])

    def test_invalid_question_index_type_does_not_advance_session(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        key = session["session_key"]
        result = answer_skill_assessment_sync(
            self.user.telegram_id, key, True, QUESTIONS[0]["correct"]
        )
        self.assertEqual(result["status"], "invalid")
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=key))
        self.assertEqual(run.current_question, 0)
        self.assertEqual(run.answers, {})

    def test_cancel_active_sessions_command_service_cancels_only_owners_sessions(self):
        start_skill_assessment_sync(self.user.telegram_id)
        start_skill_assessment_sync(self.other.telegram_id)
        self.assertEqual(cancel_active_skill_assessment_sync(self.user.telegram_id), 1)
        self.assertEqual(SkillAssessmentRun.objects.filter(user=self.user, status="active").count(), 0)
        self.assertEqual(SkillAssessmentRun.objects.filter(user=self.other, status="active").count(), 1)


    def test_compare_and_set_does_not_overwrite_a_newer_answer(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
        current_answers = {"0": QUESTIONS[0]["correct"]}
        SkillAssessmentRun.objects.filter(pk=run.pk).update(
            answers=current_answers,
            current_question=1,
        )

        updated = _compare_and_set_run(
            run,
            expected_question=0,
            answers={"0": "different-answer"},
            next_question=1,
        )

        self.assertEqual(updated, 0)
        run.refresh_from_db()
        self.assertEqual(run.current_question, 1)
        self.assertEqual(run.answers, current_answers)


if __name__ == "__main__":
    unittest.main()
