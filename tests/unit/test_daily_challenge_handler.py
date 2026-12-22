import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from tests import support
from bot.handlers import daily_challenge


class FakeStatus:
    def __init__(self):
        self.edits = []

    async def edit_text(self, text, **kwargs):
        self.edits.append((text, kwargs))


class FakeMessage:
    def __init__(self, user_id=73):
        self.from_user = SimpleNamespace(id=user_id) if user_id is not None else None
        self.answers = []

    async def answer(self, text, **kwargs):
        status = FakeStatus()
        self.answers.append((text, kwargs, status))
        return status


class FakeCallback:
    def __init__(self, user_id=73, message=None, data="challenge:hint:1"):
        self.from_user = SimpleNamespace(id=user_id) if user_id is not None else None
        self.message = message
        self.data = data
        self.answers = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs))


class DailyChallengeHandlerTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _sync_to_async(function, **kwargs):
        async def run(*args, **inner_kwargs):
            return function(*args, **inner_kwargs)
        return run

    def _patch_user_query(self, user):
        query = Mock()
        query.first.return_value = user
        patcher = patch.object(daily_challenge.BotUser.objects, "filter", return_value=query)
        patcher.start()
        self.addCleanup(patcher.stop)
        adapter = patch.object(daily_challenge, "sync_to_async", self._sync_to_async)
        adapter.start()
        self.addCleanup(adapter.stop)

    async def test_success_updates_loading_message_with_escaped_challenge(self):
        user = SimpleNamespace(primary_language="Python", experience_level="junior", goal="testing")
        self._patch_user_query(user)
        generator = patch.object(
            daily_challenge,
            "generate_and_get_daily_challenge",
            AsyncMock(return_value={"title": "<Array>", "description": "Count items", "hint": "Use a loop"}),
        )
        generator.start()
        self.addCleanup(generator.stop)
        message = FakeMessage()

        await daily_challenge.daily_challenge_handler(message)

        self.assertEqual(len(message.answers), 1)
        text, kwargs = message.answers[0][2].edits[-1]
        self.assertIn("&lt;Array&gt;", text)
        self.assertIn("parse_mode", kwargs)
        self.assertTrue(kwargs["reply_markup"].inline_keyboard)

    async def test_generation_failure_updates_status_with_retry_action(self):
        user = SimpleNamespace(primary_language="Python", experience_level="junior", goal="testing")
        self._patch_user_query(user)
        generator = patch.object(
            daily_challenge,
            "generate_and_get_daily_challenge",
            AsyncMock(side_effect=daily_challenge.DailyChallengeUnavailable),
        )
        generator.start()
        self.addCleanup(generator.stop)
        message = FakeMessage()

        await daily_challenge.daily_challenge_handler(message)

        self.assertIn("دوباره", message.answers[0][2].edits[-1][0])
        callbacks = [
            button.callback_data
            for row in message.answers[0][2].edits[-1][1]["reply_markup"].inline_keyboard
            for button in row
        ]
        self.assertIn("challenge:retry", callbacks)

    async def test_hint_callback_sends_first_hint_and_offers_next_level(self):
        patcher = patch.object(
            daily_challenge, "get_progressive_hint",
            AsyncMock(return_value={"hint": "Use a set.", "level": 1, "source": "stored"}),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        message = FakeMessage()
        callback = FakeCallback(message=message, data="challenge:hint:1")

        await daily_challenge.daily_challenge_hint(callback)

        self.assertEqual(callback.answers, [(None, {})])
        self.assertIn("Use a set", message.answers[0][0])
        callbacks = [button.callback_data for row in message.answers[0][1]["reply_markup"].inline_keyboard for button in row]
        self.assertIn("challenge:hint:2", callbacks)

    async def test_hint_callback_does_not_fall_back_around_rate_limit(self):
        patcher = patch.object(
            daily_challenge, "get_progressive_hint",
            AsyncMock(return_value={"error": "AI limit reached"}),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        message = FakeMessage()
        callback = FakeCallback(message=message, data="challenge:hint:2")
        await daily_challenge.daily_challenge_hint(callback)
        self.assertIn("AI limit reached", message.answers[0][0])

    async def test_retry_callback_acknowledges_and_repeats_challenge_request(self):
        message = FakeMessage()
        callback = FakeCallback(message=message)
        present = patch.object(daily_challenge, "_present_daily_challenge", AsyncMock())
        present_mock = present.start()
        self.addCleanup(present.stop)

        await daily_challenge.retry_daily_challenge(callback)

        callback.answers[0][0] and self.assertIn("دوباره", callback.answers[0][0])
        present_mock.assert_awaited_once_with(message, 73)


if __name__ == "__main__":
    unittest.main()