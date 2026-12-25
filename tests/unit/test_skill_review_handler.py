import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from asgiref.sync import sync_to_async
from django.utils import timezone

from tests import support
from bot.handlers import skill_assessment, skill_review
from bot.models import BotUser, LearningSkill, SkillReviewRun, UserSkillProgress
from bot.skill_assessment_bank import QUESTIONS_BY_ID
from bot.skill_taxonomy import SKILL_CATALOG


class FakeMessage:
    def __init__(self, user_id):
        self.from_user = SimpleNamespace(id=user_id)
        self.answers = []
        self.edit_reply_markup = AsyncMock()

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))


class FakeCallback:
    def __init__(self, user_id, message, data):
        self.from_user = SimpleNamespace(id=user_id)
        self.message = message
        self.data = data
        self.answers = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs))


class SkillReviewHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.user = await sync_to_async(BotUser.objects.create)(telegram_id=990000000 + uuid4().int % 100000000)
        definition = SKILL_CATALOG["testing"]
        skill, _ = await sync_to_async(LearningSkill.objects.get_or_create)(
            key="testing",
            defaults={"name": definition.name, "description": "", "category": definition.category, "aliases": list(definition.aliases)},
        )
        await sync_to_async(UserSkillProgress.objects.create)(
            user=self.user,
            skill=skill,
            mastery_score=0.6,
            weakness_score=0.4,
            assessment_count=1,
            review_interval_days=1,
            next_review_at=timezone.now() - timedelta(minutes=1),
        )

    async def test_start_command_sends_due_review_question(self):
        message = FakeMessage(self.user.telegram_id)
        await skill_review.start_skill_review(message)
        self.assertEqual(len(message.answers), 1)
        self.assertIn("مرور فاصله‌دار ۱ از ۱", message.answers[0][0])
        self.assertEqual(message.answers[0][1]["parse_mode"], "HTML")
        self.assertIsNotNone(message.answers[0][1]["reply_markup"])

    async def test_no_due_message_does_not_start_a_session(self):
        await sync_to_async(UserSkillProgress.objects.filter(user=self.user).update)(
            next_review_at=timezone.now() + timedelta(days=2)
        )
        message = FakeMessage(self.user.telegram_id)
        await skill_review.start_skill_review(message)
        self.assertIn("مرور سررسیدشده‌ای نداری", message.answers[0][0])
        self.assertIn("حدود ۲ روز دیگر", message.answers[0][0])
        self.assertEqual(await sync_to_async(SkillReviewRun.objects.filter(user=self.user).count)(), 0)

    async def test_callback_completes_review_and_old_button_cannot_repeat_result(self):
        from bot.services.skill_review_service import start_skill_review_sync
        session = await sync_to_async(start_skill_review_sync)(self.user.telegram_id)
        question = QUESTIONS_BY_ID[session["question"]["question_id"]]
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(
            self.user.telegram_id,
            message,
            f"skillreview:{session['session_key']}:0:{question['correct']}",
        )
        await skill_review.skill_review_callback(query)
        self.assertIn("مرور مهارت‌ها تمام شد", message.answers[0][0])
        self.assertEqual(query.answers, [(None, {})])
        self.assertEqual(message.edit_reply_markup.await_count, 1)

        await skill_review.skill_review_callback(query)
        self.assertEqual(len(message.answers), 1)
        self.assertEqual(query.answers[-1][0], "این جلسهٔ مرور قبلاً به پایان رسیده است.")

    async def test_generic_cancel_command_cancels_active_review_session(self):
        from bot.services.skill_review_service import start_skill_review_sync
        session = await sync_to_async(start_skill_review_sync)(self.user.telegram_id)
        message = FakeMessage(self.user.telegram_id)

        await skill_assessment.cancel_active_assessment_command(message)

        run = await sync_to_async(SkillReviewRun.objects.get)(session_key=UUID(hex=session["session_key"]))
        self.assertEqual(run.status, "cancelled")
        self.assertIn("مرور مهارت‌ها لغو شد", message.answers[0][0])

    async def test_cancel_button_cancels_the_session(self):
        from bot.services.skill_review_service import start_skill_review_sync
        session = await sync_to_async(start_skill_review_sync)(self.user.telegram_id)
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(self.user.telegram_id, message, f"skillreview:cancel:{session['session_key']}")
        await skill_review.skill_review_callback(query)
        run = await sync_to_async(SkillReviewRun.objects.get)(session_key=UUID(hex=session["session_key"]))
        self.assertEqual(run.status, "cancelled")
        self.assertIn("مرور مهارت‌ها متوقف شد", message.answers[0][0])


if __name__ == "__main__":
    unittest.main()
