import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from tests import support
from bot.handlers import challenge_done, menu, my_attempts, profile, start
from bot.states import ChallengeSubmission, Onboarding


class FakeStatus:
    def __init__(self):
        self.edits = []

    async def edit_text(self, text, **kwargs):
        self.edits.append((text, kwargs))


class FakeMessage:
    def __init__(self, text="", user_id=73):
        self.text = text
        self.from_user = SimpleNamespace(id=user_id, username="learner") if user_id is not None else None
        self.answers = []

    async def answer(self, text, **kwargs):
        status = FakeStatus()
        self.answers.append((text, kwargs, status))
        return status


class FakeState:
    def __init__(self):
        self.current = None
        self.data = {}
        self.cleared = False

    async def set_state(self, value):
        self.current = value.state

    async def update_data(self, **values):
        self.data.update(values)

    async def clear(self):
        self.current = None
        self.data.clear()
        self.cleared = True

    async def get_state(self):
        return self.current


class NavigationHandlerTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _sync_to_async(function, **kwargs):
        async def run(*args, **inner_kwargs):
            return function(*args, **inner_kwargs)
        return run

    async def test_start_database_error_is_visible(self):
        user_lookup = patch.object(start, "get_or_create_user_safe", AsyncMock(side_effect=RuntimeError("database unavailable")))
        user_lookup.start()
        self.addCleanup(user_lookup.stop)
        message = FakeMessage("/start")

        await start.start_handler(message, FakeState())

        self.assertIn("بارگذاری پروفایلت انجام نشد", message.answers[-1][0])

    async def test_start_resumes_incomplete_profile_at_correct_step(self):
        user = SimpleNamespace(primary_language="Python", experience_level=None, goal=None)
        user_lookup = patch.object(start, "get_or_create_user_safe", AsyncMock(return_value=(user, False)))
        user_lookup.start()
        self.addCleanup(user_lookup.stop)
        state = FakeState()
        message = FakeMessage("/start")

        await start.start_handler(message, state)

        self.assertEqual(state.current, Onboarding.experience.state)
        self.assertIn("گام ۲ از ۳", message.answers[-1][0])

    async def test_challenge_done_starts_submission_only_when_challenge_exists(self):
        user = SimpleNamespace(primary_language="Python", experience_level="junior", goal="testing")
        user_query = Mock()
        user_query.first.return_value = user
        challenge_query = Mock()
        challenge_query.first.return_value = SimpleNamespace(challenge_key="today-key")
        attempt_query = Mock()
        attempt_query.first.return_value = None
        user_lookup = patch.object(challenge_done.BotUser.objects, "filter", return_value=user_query)
        challenge_lookup = patch.object(challenge_done.DailyChallenge.objects, "filter", return_value=challenge_query)
        attempt_lookup = patch.object(challenge_done.ChallengeAttempt.objects, "filter", return_value=attempt_query)
        adapter = patch.object(challenge_done, "sync_to_async", self._sync_to_async)
        for item in (user_lookup, challenge_lookup, attempt_lookup, adapter):
            item.start()
            self.addCleanup(item.stop)
        state = FakeState()
        message = FakeMessage()

        await challenge_done._begin_submission(message, 73, state)

        self.assertEqual(state.current, ChallengeSubmission.awaiting_submission.state)
        self.assertEqual(state.data["challenge_key"], "today-key")
        self.assertTrue(state.data["submission_session_id"])
        self.assertIn(".py", message.answers[-1][0])
        self.assertIn("۲۰۰ کیلوبایت", message.answers[-1][0])

    async def test_challenge_done_without_daily_challenge_does_not_enter_submission_state(self):
        user = SimpleNamespace(primary_language="Python", experience_level="junior", goal="testing")
        user_query = Mock()
        user_query.first.return_value = user
        challenge_query = Mock()
        challenge_query.first.return_value = None
        user_lookup = patch.object(challenge_done.BotUser.objects, "filter", return_value=user_query)
        challenge_lookup = patch.object(challenge_done.DailyChallenge.objects, "filter", return_value=challenge_query)
        adapter = patch.object(challenge_done, "sync_to_async", self._sync_to_async)
        for item in (user_lookup, challenge_lookup, adapter):
            item.start()
            self.addCleanup(item.stop)
        state = FakeState()
        message = FakeMessage()

        await challenge_done._begin_submission(message, 73, state)

        self.assertIsNone(state.current)
        self.assertIn("/daily_challenge", message.answers[-1][0])

    async def test_progress_screen_has_empty_state_and_main_menu(self):
        user = SimpleNamespace(telegram_id=73)
        user_query = Mock()
        user_query.first.return_value = user
        lookup = patch.object(my_attempts.BotUser.objects, "filter", return_value=user_query)
        attempts = patch.object(my_attempts, "get_last_attempts", AsyncMock(return_value=[]))
        streak = patch.object(my_attempts, "compute_streak_for_user", AsyncMock(return_value=0))
        adapter = patch.object(my_attempts, "sync_to_async", self._sync_to_async)
        for item in (lookup, attempts, streak, adapter):
            item.start()
            self.addCleanup(item.stop)
        message = FakeMessage()

        await my_attempts._show_progress(message, 73)

        text, kwargs = message.answers[0][2].edits[-1]
        self.assertIn("هنوز تمرینی ثبت نکرده‌ای", text)
        self.assertEqual(kwargs["parse_mode"], "HTML")
        self.assertNotIn("reply_markup", kwargs)

    async def test_profile_dynamic_content_is_rendered_safely(self):
        user = SimpleNamespace(primary_language="<Python>", experience_level="mid", goal="build apps", username="learner")
        lookup = patch.object(profile, "get_user", AsyncMock(return_value=user))
        lookup.start()
        self.addCleanup(lookup.stop)
        message = FakeMessage("/profile")

        await profile.profile_handler(message)

        text, kwargs, _ = message.answers[-1]
        self.assertIn("&lt;Python&gt;", text)
        self.assertEqual(kwargs["parse_mode"], "HTML")
        self.assertIsNotNone(kwargs["reply_markup"])


    async def test_profile_edit_failure_acknowledges_callback_only_once(self):
        answers = []

        async def answer(text=None, **kwargs):
            answers.append((text, kwargs))

        query = SimpleNamespace(
            message=FakeMessage(),
            from_user=SimpleNamespace(id=73),
            answer=answer,
        )
        state = FakeState()
        with patch.object(
            profile,
            "clear_active_submission_state",
            AsyncMock(return_value=False),
        ):
            await profile.edit_profile_callback(query, state)

        self.assertEqual(len(answers), 1)
        self.assertTrue(answers[0][1].get("show_alert"))
        self.assertIsNone(state.current)

    async def test_unknown_message_receives_main_menu_fallback(self):
        message = FakeMessage("what now?")

        await menu.unsupported_message(message)

        self.assertIn("/help", message.answers[-1][0])
        self.assertIsNotNone(message.answers[-1][1]["reply_markup"])


if __name__ == "__main__":
    unittest.main()
