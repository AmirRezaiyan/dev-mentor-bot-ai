import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from asgiref.sync import sync_to_async
from tests import support
from bot.handlers import skill_assessment
from bot.models import BotUser, SkillAssessmentRun
from bot.skill_assessment_bank import QUESTIONS_BY_ID
from bot.services.skill_assessment_service import (
    TOTAL_QUESTIONS,
    answer_skill_assessment_sync,
    start_skill_assessment_sync,
)
from bot.states import CodeReviewSubmission


class FakeState:
    def __init__(self):
        self.current = CodeReviewSubmission.awaiting_code
        self.cleared = False

    async def clear(self):
        self.current = None
        self.cleared = True


class FakeMessage:
    def __init__(self, user_id):
        self.from_user = SimpleNamespace(id=user_id)
        self.answers = []
        self.edit_reply_markup = AsyncMock()

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))
        return SimpleNamespace(edit_text=AsyncMock())


class FakeCallback:
    def __init__(self, user_id, message, data):
        self.from_user = SimpleNamespace(id=user_id)
        self.message = message
        self.data = data
        self.answers = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs))


class SkillAssessmentHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user = await sync_to_async(BotUser.objects.create)(
            telegram_id=960000000 + uuid4().int % 100000000
        )

    async def test_start_explains_adaptive_twelve_question_assessment(self):
        state = FakeState()
        message = FakeMessage(self.user.telegram_id)
        cleanup = patch.object(
            skill_assessment, "clear_active_submission_state", new=AsyncMock(return_value=None)
        )
        cleanup.start()
        self.addCleanup(cleanup.stop)

        await skill_assessment.start_skill_assessment(message, state)

        self.assertTrue(state.cleared)
        self.assertEqual(len(message.answers), 1)
        self.assertIn("پرسش ۱ از ۱۲", message.answers[0][0])
        self.assertIn("پرسش دوم هر مهارت", message.answers[0][0])
        self.assertEqual(
            await sync_to_async(SkillAssessmentRun.objects.filter(user=self.user, status="active").count)(),
            1,
        )

    async def test_failed_claim_cleanup_preserves_existing_fsm_state(self):
        state = FakeState()
        message = FakeMessage(self.user.telegram_id)
        with patch.object(
            skill_assessment, "clear_active_submission_state", new=AsyncMock(return_value=False)
        ), patch.object(
            skill_assessment, "start_skill_assessment_sync"
        ) as start:
            await skill_assessment.start_skill_assessment(message, state)
        self.assertFalse(state.cleared)
        start.assert_not_called()
        self.assertIn("ارسال قبلی هنوز در حال پردازش است", message.answers[0][0])

    async def test_final_callback_shows_adaptive_assessment_completion(self):
        session = await sync_to_async(start_skill_assessment_sync)(self.user.telegram_id)
        key = session["session_key"]

        def answer_first_eleven():
            for _ in range(TOTAL_QUESTIONS - 1):
                run = SkillAssessmentRun.objects.get(session_key=UUID(hex=key))
                position = run.current_question
                plan_item = run.question_plan[position // 2]
                qid = plan_item["initial_question_id"] if position % 2 == 0 else plan_item["followup_question_id"]
                question = QUESTIONS_BY_ID[qid]
                answer_skill_assessment_sync(
                    self.user.telegram_id, key, position, question["correct"]
                )
            run = SkillAssessmentRun.objects.get(session_key=UUID(hex=key))
            plan_item = run.question_plan[run.current_question // 2]
            question_id = plan_item["followup_question_id"]
            return run.current_question, QUESTIONS_BY_ID[question_id]["correct"]

        final_index, final_answer = await sync_to_async(answer_first_eleven)()
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(
            self.user.telegram_id,
            message,
            f"assess:{key}:{final_index}:{final_answer}",
        )
        await skill_assessment.skill_assessment_callback(query)

        self.assertEqual(query.answers, [(None, {})])
        self.assertIn("سنجش هوشمند مهارت کامل شد", message.answers[0][0])
        self.assertNotIn("قبلاً تکمیل", message.answers[0][0])
        message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)

        # Repeated taps on the old final-question buttons cannot resend the result.
        await skill_assessment.skill_assessment_callback(query)
        self.assertEqual(len(message.answers), 1)
        self.assertEqual(query.answers[-1][0], "این جلسه قبلاً به پایان رسیده است. نتیجهٔ آن در سابقه‌ات ثبت شده.")
        self.assertEqual(message.edit_reply_markup.await_count, 2)

    async def test_stale_question_callback_does_not_duplicate_the_current_question(self):
        session = await sync_to_async(start_skill_assessment_sync)(self.user.telegram_id)
        key = session["session_key"]
        question = QUESTIONS_BY_ID[session["question"]["question_id"]]
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(
            self.user.telegram_id,
            message,
            f"assess:{key}:0:{question['correct']}",
        )

        await skill_assessment.skill_assessment_callback(query)
        self.assertEqual(len(message.answers), 1)
        self.assertEqual(query.answers, [(None, {})])

        # The same callback is stale now. It is acknowledged and disabled, but
        # the already-delivered next question is not sent a second time.
        await skill_assessment.skill_assessment_callback(query)
        self.assertEqual(len(message.answers), 1)
        self.assertEqual(query.answers[-1][0], "به این پرسش قبلاً پاسخ داده‌ای. پرسش بعدی را ادامه بده.")
        self.assertEqual(message.edit_reply_markup.await_count, 2)

    async def test_inline_cancel_button_cancels_assessment_session(self):
        session = await sync_to_async(start_skill_assessment_sync)(self.user.telegram_id)
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(
            self.user.telegram_id,
            message,
            f"assess:cancel:{session['session_key']}",
        )

        await skill_assessment.skill_assessment_callback(query)

        run = await sync_to_async(SkillAssessmentRun.objects.get)(
            session_key=UUID(hex=session["session_key"])
        )
        self.assertEqual(run.status, "cancelled")
        self.assertEqual(query.answers, [("آزمون لغو شد.", {})])
        self.assertIn("سنجش مهارت متوقف شد", message.answers[0][0])

    async def test_cancel_command_cancels_only_the_calling_users_session(self):
        session = await sync_to_async(start_skill_assessment_sync)(self.user.telegram_id)
        message = FakeMessage(self.user.telegram_id)
        await skill_assessment.cancel_active_assessment_command(message)
        run = await sync_to_async(SkillAssessmentRun.objects.get)(
            session_key=UUID(hex=session["session_key"])
        )
        self.assertEqual(run.status, "cancelled")
        self.assertIn("سنجش مهارت متوقف شد", message.answers[0][0])


if __name__ == "__main__":
    unittest.main()
