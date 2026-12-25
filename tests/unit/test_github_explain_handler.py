import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests import support
from bot.handlers import github_explain
from bot.utils.security import UserRateLimiter
from bot.states import GitHubExplanation, Onboarding


class FakeMessage:
    def __init__(self, user_id=1, text="", message_id=501):
        self.from_user = SimpleNamespace(id=user_id) if user_id is not None else None
        self.text = text
        self.message_id = message_id
        self.answers = []

    async def answer(self, text, **kwargs):
        self.answers.append(text)
        return self


class FakeState:
    def __init__(self, data, current=GitHubExplanation.awaiting_url.state):
        self.data = data
        self.current = current
        self.cleared = False

    async def get_state(self):
        return self.current

    async def get_data(self):
        return dict(self.data)

    async def clear(self):
        self.current = None
        self.data.clear()
        self.cleared = True

    async def set_state(self, value):
        self.current = value.state

    async def update_data(self, **values):
        self.data.update(values)
        return dict(self.data)


class FakeCallback:
    def __init__(self, user_id=1, message=None):
        self.from_user = SimpleNamespace(id=user_id)
        self.message = message
        self.answers = []

    async def answer(self, text=None, **kwargs):
        self.answers.append(text)


class GitHubExplainHandlerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.limiter_patch = patch.object(github_explain, "_explain_limiter", UserRateLimiter(30))
        self.limiter_patch.start()
        self.addCleanup(self.limiter_patch.stop)
        self.service_patch = patch.object(github_explain, "explain_github_repo", AsyncMock(return_value="project summary"))
        self.service = self.service_patch.start()
        self.addCleanup(self.service_patch.stop)

    async def test_command_accepts_a_valid_repository_url(self):
        message = FakeMessage(text="/explain_github https://github.com/acme/widget")
        await github_explain.explain_github_command(message)
        self.service.assert_awaited_once_with("https://github.com/acme/widget", telegram_id=1)
        self.assertEqual(message.answers[-1], "<b>🔎 توضیح مخزن</b>\n\nproject summary")

    async def test_command_rejects_invalid_url_without_calling_service(self):
        message = FakeMessage(text="/explain_github https://example.com/acme/widget")
        await github_explain.explain_github_command(message)
        self.service.assert_not_awaited()
        self.assertIn("این لینک معتبر نیست", message.answers[-1])

    async def test_command_without_link_prompts_user(self):
        message = FakeMessage(text="/explain_github")
        await github_explain.explain_github_command(message)
        self.service.assert_not_awaited()
        self.assertIn("لینک", message.answers[-1])

    async def test_command_and_message_share_one_rate_limit(self):
        command = FakeMessage(user_id=8, text="/explain_github https://github.com/acme/one")
        message = FakeMessage(user_id=8, text="https://github.com/acme/two")
        await github_explain.explain_github_command(command)
        await github_explain.catch_github_url(message)
        self.assertEqual(self.service.await_count, 1)
        self.assertIn("صبر", message.answers[-1])

    async def test_different_users_have_independent_rate_limits(self):
        first = FakeMessage(user_id=8, text="https://github.com/acme/one")
        second = FakeMessage(user_id=9, text="https://github.com/acme/two")
        await github_explain.catch_github_url(first)
        await github_explain.catch_github_url(second)
        self.assertEqual(self.service.await_count, 2)

    async def test_missing_from_user_is_denied_safely(self):
        message = FakeMessage(user_id=None, text="https://github.com/acme/widget")
        await github_explain.catch_github_url(message)
        self.service.assert_not_awaited()
        self.assertIn("اطلاعات حساب تلگرامت", message.answers[-1])

    async def test_command_without_from_user_is_denied_safely(self):
        message = FakeMessage(user_id=None, text="/explain_github https://github.com/acme/widget")
        await github_explain.explain_github_command(message)
        self.service.assert_not_awaited()
        self.assertIn("اطلاعات حساب تلگرامت", message.answers[-1])

    async def test_service_errors_are_reported_for_both_routes(self):
        self.service.side_effect = RuntimeError("service unavailable")
        command = FakeMessage(user_id=8, text="/explain_github https://github.com/acme/one")
        await github_explain.explain_github_command(command)
        self.assertTrue(any("تحلیل مخزن کامل نشد" in answer for answer in command.answers))

        self.service.reset_mock(side_effect=True)
        self.service.side_effect = RuntimeError("service unavailable")
        message = FakeMessage(user_id=9, text="https://github.com/acme/two")
        await github_explain.catch_github_url(message)
        self.assertTrue(any("تحلیل مخزن کامل نشد" in answer for answer in message.answers))

    async def test_free_text_repository_failure_keeps_retry_context(self):
        self.service.side_effect = RuntimeError("service unavailable")
        message = FakeMessage(user_id=8, text="Please review https://github.com/acme/widget")
        state = FakeState({})

        with patch.object(github_explain, "_allow_explain_request", return_value=True):
            await github_explain.catch_github_url(message, state)

        self.assertEqual(state.current, GitHubExplanation.awaiting_url.state)
        self.assertEqual(state.data["repo_url"], "https://github.com/acme/widget")
        self.assertTrue(any("تحلیل مخزن کامل نشد" in answer for answer in message.answers))

        retry_message = FakeMessage(user_id=8)
        callback = FakeCallback(user_id=8, message=retry_message)
        self.service.side_effect = None
        self.service.return_value = "retried summary"
        with patch.object(github_explain, "_allow_explain_request", return_value=True):
            await github_explain.retry_github_explanation(callback, state)

        self.service.assert_awaited_with("https://github.com/acme/widget", telegram_id=8)
        self.assertIsNone(state.current)

    async def test_retry_callback_acknowledges_and_reuses_saved_url(self):
        message = FakeMessage()
        callback = FakeCallback(message=message)
        retry = patch.object(github_explain, "_explain_repository", AsyncMock())
        retry_mock = retry.start()
        self.addCleanup(retry.stop)
        state = FakeState({
            "repo_url": "https://github.com/acme/widget",
            "github_request_id": "request-1",
            "retry_message_id": message.message_id,
        })

        await github_explain.retry_github_explanation(callback, state)

        self.assertEqual(len(callback.answers), 1)
        retry_mock.assert_awaited_once_with(message, 1, "https://github.com/acme/widget", state)

    async def test_stale_retry_callback_does_not_replace_an_unrelated_fsm_state(self):
        message = FakeMessage()
        callback = FakeCallback(message=message)
        state = FakeState(
            {"repo_url": "https://github.com/acme/widget", "github_request_id": "request-1"},
            current=Onboarding.language.state,
        )

        await github_explain.retry_github_explanation(callback, state)

        self.service.assert_not_awaited()
        self.assertEqual(state.current, Onboarding.language.state)
        self.assertEqual(state.data["repo_url"], "https://github.com/acme/widget")
        self.assertIn("دیگر فعال نیست", callback.answers[-1])

    async def test_menu_and_help_cancel_the_waiting_github_url_state(self):
        for text in ("/menu", "/help", "❔ راهنما", "لغو عملیات"):
            with self.subTest(text=text):
                state = FakeState({"repo_url": "https://github.com/acme/widget"})
                message = FakeMessage(user_id=1, text=text)

                await github_explain.cancel_github_explanation(message, state)

                self.assertTrue(state.cleared)
                self.assertIsNone(state.current)
                self.assertTrue(any("لغو شد" in answer for answer in message.answers))

    async def test_menu_callback_clears_the_waiting_github_url_state(self):
        state = FakeState({"repo_url": "https://github.com/acme/widget"})
        message = FakeMessage()
        callback = FakeCallback(message=message)

        await github_explain.leave_github_for_menu_callback(callback, state)

        self.assertTrue(state.cleared)
        self.assertIsNone(state.current)
        self.assertIn("منوی اصلی", message.answers[-1])

    async def test_old_analysis_completion_cannot_clear_a_new_fsm_flow(self):
        message = FakeMessage(user_id=8)
        state = FakeState({})

        async def switch_to_onboarding(*args, **kwargs):
            state.current = Onboarding.language.state
            state.data = {"language_candidate": "Ballerina"}
            return "old request result"

        with patch.object(
            github_explain,
            "explain_github_repo",
            new=AsyncMock(side_effect=switch_to_onboarding),
        ), patch.object(github_explain, "_allow_explain_request", return_value=True):
            await github_explain._explain_repository(
                message,
                8,
                "https://github.com/acme/widget",
                state,
            )

        self.assertEqual(state.current, Onboarding.language.state)
        self.assertEqual(state.data["language_candidate"], "Ballerina")

    async def test_old_retry_button_cannot_retry_a_new_github_request(self):
        message = FakeMessage(message_id=100)
        callback = FakeCallback(message=message)
        state = FakeState({
            "repo_url": "https://github.com/acme/new",
            "github_request_id": "new-request",
            "retry_message_id": 200,
        })

        await github_explain.retry_github_explanation(callback, state)

        self.service.assert_not_awaited()
        self.assertIn("درخواست قبلی", callback.answers[-1])

    async def test_github_rate_limit_uses_requesting_user_not_bot_message(self):
        message = FakeMessage(user_id=999, text="status message")
        limiter = patch.object(github_explain._explain_limiter, "allow", return_value=True)
        limiter_mock = limiter.start()
        self.addCleanup(limiter.stop)
        self.service.return_value = "project summary"

        await github_explain._explain_repository(message, 42, "https://github.com/acme/widget")

        limiter_mock.assert_called_once_with(42)


if __name__ == "__main__":
    unittest.main()
