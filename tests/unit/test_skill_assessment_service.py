import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import IntegrityError, transaction

from tests import support
from bot.models import BotUser, LearningSkill, SkillAssessment, SkillAssessmentRun, UserSkillProgress
from bot.skill_assessment_bank import QUESTIONS_BY_ID, QUESTIONS_BY_SKILL, SKILL_KEYS
from bot.services import skill_assessment_service as service
from bot.services.skill_assessment_service import (
    _compare_and_set_run,
    answer_skill_assessment_sync,
    cancel_active_skill_assessment_sync,
    cancel_skill_assessment_sync,
    start_skill_assessment_sync,
)
from bot.skill_taxonomy import SKILL_CATALOG


def _question_for_position(run):
    position = run.current_question
    skill_plan = run.question_plan[position // service.QUESTIONS_PER_SKILL]
    key = "initial_question_id" if position % service.QUESTIONS_PER_SKILL == 0 else "followup_question_id"
    return QUESTIONS_BY_ID[skill_plan[key]]


def _complete_run(user, session_key, *, all_correct=True):
    result = None
    for _ in range(service.TOTAL_QUESTIONS):
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session_key))
        question = _question_for_position(run)
        selected = question["correct"]
        if not all_correct:
            selected = next(option for option in question["options"] if option != question["correct"])
        result = answer_skill_assessment_sync(
            user.telegram_id, session_key, run.current_question, selected
        )
    return result


class SmartSkillAssessmentServiceTests(unittest.TestCase):
    def setUp(self):
        self.user = BotUser.objects.create(telegram_id=940000000 + uuid4().int % 100000000)
        self.other = BotUser.objects.create(telegram_id=950000000 + uuid4().int % 100000000)

    def test_assessment_is_twelve_questions_with_six_skill_observations(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        self.assertEqual(session["question"]["total"], service.TOTAL_QUESTIONS)
        self.assertEqual(session["question"]["difficulty"], "medium")
        result = _complete_run(self.user, session["session_key"])

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["summary"]["correct"], service.TOTAL_QUESTIONS)
        self.assertTrue(result["summary"]["adaptive"])
        self.assertEqual(len(result["summary"]["skills"]), len(SKILL_KEYS))
        self.assertTrue(all(item["level"] == "strong" for item in result["summary"]["skills"]))

        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.current_question, service.TOTAL_QUESTIONS)
        self.assertEqual(len(run.answers), service.TOTAL_QUESTIONS)
        self.assertEqual(len(run.question_plan), len(SKILL_KEYS))
        self.assertTrue(all(
            QUESTIONS_BY_ID[item["followup_question_id"]]["difficulty"] == "hard"
            for item in run.question_plan
        ))
        observations = SkillAssessment.objects.filter(assessment_run=run)
        self.assertEqual(observations.count(), len(SKILL_KEYS))
        self.assertTrue(all(item.source == "assessment" and item.challenge_id is None for item in observations))
        self.assertEqual(UserSkillProgress.objects.filter(user=self.user).count(), len(SKILL_KEYS))

    def test_incorrect_answers_create_actionable_skill_gaps_and_easy_followups(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        result = _complete_run(self.user, session["session_key"], all_correct=False)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["summary"]["correct"], 0)
        self.assertTrue(all(item["level"] == "needs_practice" for item in result["summary"]["skills"]))
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
        self.assertTrue(all(
            QUESTIONS_BY_ID[item["followup_question_id"]]["difficulty"] == "easy"
            for item in run.question_plan
        ))
        progress = UserSkillProgress.objects.get(user=self.user, skill__key="data_structures")
        self.assertGreater(progress.weakness_score, 0.5)

    def test_second_question_adapts_up_after_correct_and_down_after_wrong(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        first = session["question"]
        question = QUESTIONS_BY_ID[first["question_id"]]
        result = answer_skill_assessment_sync(
            self.user.telegram_id, session["session_key"], 0, question["correct"]
        )
        self.assertEqual(result["status"], "next")
        self.assertEqual(result["question"]["skill_key"], first["skill_key"])
        self.assertEqual(result["question"]["difficulty"], "hard")

        second_user = BotUser.objects.create(telegram_id=960000000 + uuid4().int % 100000000)
        second_session = start_skill_assessment_sync(second_user.telegram_id)
        second_first = second_session["question"]
        second_question = QUESTIONS_BY_ID[second_first["question_id"]]
        wrong = next(option for option in second_question["options"] if option != second_question["correct"])
        adapted = answer_skill_assessment_sync(
            second_user.telegram_id, second_session["session_key"], 0, wrong
        )
        self.assertEqual(adapted["status"], "next")
        self.assertEqual(adapted["question"]["skill_key"], second_first["skill_key"])
        self.assertEqual(adapted["question"]["difficulty"], "easy")

    def test_previous_weak_skills_are_prioritized_and_set_initial_difficulty(self):
        for key, mastery, weakness in (("oop", 0.40, 0.60), ("security", 0.90, 0.10)):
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
            UserSkillProgress.objects.create(
                user=self.user, skill=skill, mastery_score=mastery,
                weakness_score=weakness, assessment_count=3,
            )
        session = start_skill_assessment_sync(self.user.telegram_id)
        plan = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"])).question_plan
        self.assertEqual(plan[0]["skill"], "oop")
        self.assertEqual(plan[-1]["skill"], "security")
        self.assertEqual(plan[0]["initial_difficulty"], "easy")
        self.assertEqual(plan[-1]["initial_difficulty"], "hard")
        self.assertEqual(session["question"]["skill_key"], "oop")
        self.assertEqual(session["question"]["difficulty"], "easy")

    def test_stale_answers_and_cross_user_callbacks_are_rejected(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        question = QUESTIONS_BY_ID[session["question"]["question_id"]]
        first = answer_skill_assessment_sync(
            self.user.telegram_id, session["session_key"], 0, question["correct"]
        )
        self.assertEqual(first["status"], "next")
        stale = answer_skill_assessment_sync(
            self.user.telegram_id, session["session_key"], 0, question["correct"]
        )
        self.assertEqual(stale["status"], "stale")
        self.assertEqual(stale["question"]["index"], 1)
        foreign = answer_skill_assessment_sync(self.other.telegram_id, session["session_key"], 1, "a")
        self.assertEqual(foreign["status"], "not_found")
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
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
        result = _complete_run(self.user, session["session_key"])
        self.assertEqual(result["status"], "completed")
        repeated = answer_skill_assessment_sync(
            self.user.telegram_id, session["session_key"], service.TOTAL_QUESTIONS - 1, "a"
        )
        self.assertEqual(repeated["status"], "already_completed")
        self.assertEqual(
            SkillAssessment.objects.filter(
                assessment_run__session_key=UUID(hex=session["session_key"])
            ).count(),
            len(SKILL_KEYS),
        )

    def test_invalid_question_index_type_does_not_advance_session(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        result = answer_skill_assessment_sync(self.user.telegram_id, session["session_key"], True, "a")
        self.assertEqual(result["status"], "invalid")
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
        self.assertEqual(run.current_question, 0)
        self.assertEqual(run.answers, {})

    def test_final_answer_failure_rolls_back_completion_and_can_be_retried(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        for _ in range(service.TOTAL_QUESTIONS - 1):
            run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
            question = _question_for_position(run)
            answer_skill_assessment_sync(
                self.user.telegram_id, session["session_key"], run.current_question, question["correct"]
            )
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
        last_question = _question_for_position(run)
        with patch.object(service, "record_skill_assessments_sync", side_effect=RuntimeError("database unavailable")):
            with self.assertRaisesRegex(RuntimeError, "database unavailable"):
                answer_skill_assessment_sync(
                    self.user.telegram_id, session["session_key"], run.current_question, last_question["correct"]
                )
        run.refresh_from_db()
        self.assertEqual(run.status, "active")
        self.assertEqual(run.current_question, service.TOTAL_QUESTIONS - 1)
        self.assertEqual(SkillAssessment.objects.filter(assessment_run=run).count(), 0)
        retried = answer_skill_assessment_sync(
            self.user.telegram_id, session["session_key"], run.current_question, last_question["correct"]
        )
        self.assertEqual(retried["status"], "completed")
        self.assertEqual(SkillAssessment.objects.filter(assessment_run=run).count(), len(SKILL_KEYS))

    def test_cancel_active_sessions_cancels_only_the_calling_users_session(self):
        start_skill_assessment_sync(self.user.telegram_id)
        start_skill_assessment_sync(self.other.telegram_id)
        self.assertEqual(cancel_active_skill_assessment_sync(self.user.telegram_id), 1)
        self.assertEqual(SkillAssessmentRun.objects.filter(user=self.user, status="active").count(), 0)
        self.assertEqual(SkillAssessmentRun.objects.filter(user=self.other, status="active").count(), 1)

    def test_compare_and_set_does_not_overwrite_a_newer_answer(self):
        session = start_skill_assessment_sync(self.user.telegram_id)
        run = SkillAssessmentRun.objects.get(session_key=UUID(hex=session["session_key"]))
        current_answers = {"0": {"answer": "a"}}
        SkillAssessmentRun.objects.filter(pk=run.pk).update(answers=current_answers, current_question=1)
        updated = _compare_and_set_run(
            run, expected_question=0, answers={"0": {"answer": "different"}}, next_question=1
        )
        self.assertEqual(updated, 0)
        run.refresh_from_db()
        self.assertEqual(run.current_question, 1)
        self.assertEqual(run.answers, current_answers)


if __name__ == "__main__":
    unittest.main()
