import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from asgiref.sync import sync_to_async

from tests import support
from bot.handlers import learning_analytics
from bot.models import BotUser


class FakeMessage:
    def __init__(self, user_id=None):
        self.from_user = SimpleNamespace(id=user_id) if user_id is not None else None
        self.answers = []

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))


class LearningAnalyticsHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.telegram_id = 810000000 + uuid4().int % 100000000
        await sync_to_async(BotUser.objects.create)(
            telegram_id=self.telegram_id,
            primary_language="Python",
        )

    async def test_registered_user_receives_read_only_analytics_report(self):
        message = FakeMessage(self.telegram_id)
        await learning_analytics.learning_analytics_handler(message)
        self.assertEqual(len(message.answers), 1)
        rendered, options = message.answers[0]
        self.assertIn("گزارش تحلیلی یادگیری", rendered)
        self.assertIn("روزهای فعال: ۰ از ۷ روز اخیر", rendered)
        self.assertEqual(options["parse_mode"], "HTML")
        self.assertIsNotNone(options["reply_markup"])

    async def test_unregistered_user_receives_onboarding_guidance(self):
        message = FakeMessage(self.telegram_id + 100000001)
        await learning_analytics.learning_analytics_handler(message)
        self.assertIn("/start", message.answers[0][0])
        self.assertIsNotNone(message.answers[0][1]["reply_markup"])

    async def test_missing_telegram_identity_is_handled(self):
        message = FakeMessage()
        await learning_analytics.learning_analytics_handler(message)
        self.assertIn("اطلاعات حساب", message.answers[0][0])

    async def test_database_failure_returns_a_safe_retry_message(self):
        message = FakeMessage(self.telegram_id)
        with patch.object(
            learning_analytics,
            "get_learning_analytics_sync",
            side_effect=RuntimeError("database unavailable"),
        ):
            await learning_analytics.learning_analytics_handler(message)
        self.assertIn("گزارش تحلیلی آماده نشد", message.answers[0][0])
        self.assertNotIn("database unavailable", message.answers[0][0])


if __name__ == "__main__":
    unittest.main()
