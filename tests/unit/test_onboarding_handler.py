import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from asgiref.sync import sync_to_async
from tests import support
from bot.handlers import onboarding
from bot.models import BotUser
from bot.states import Onboarding


class FakeState:
    def __init__(self, value=Onboarding.language.state):
        self.value = value
        self.cleared = False
        self.data = {}

    async def get_state(self):
        return self.value

    async def set_state(self, value):
        self.value = value.state

    async def clear(self):
        self.value = None
        self.cleared = True
        self.data = {}

    async def get_data(self):
        return dict(self.data)

    async def set_data(self, data):
        self.data = dict(data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)
        return dict(self.data)


class FakeMessage:
    def __init__(self, text=None, message_id=100):
        self.text = text
        self.message_id = message_id
        self.from_user = SimpleNamespace(id=42)
        self.answers = []

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))
        return SimpleNamespace(message_id=self.message_id)


class FakeCallback:
    def __init__(self, data, message=None):
        self.data = data
        self.message = message
        self.from_user = SimpleNamespace(id=42)
        self.answers = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs))


class OnboardingHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_language_is_rejected_without_advancing(self):
        state = FakeState()
        message = FakeMessage("   ")
        save = patch.object(onboarding, "update_user_field", AsyncMock())
        save_mock = save.start()
        self.addCleanup(save.stop)

        await onboarding.language_handler(message, state)

        save_mock.assert_not_awaited()
        self.assertEqual(state.value, Onboarding.language.state)
        self.assertIn("1 تا 100", message.answers[-1][0])

    async def test_old_language_confirmation_button_cannot_confirm_a_new_candidate(self):
        state = FakeState(Onboarding.language_custom.state)
        current_message = FakeMessage("Ballerina", message_id=202)
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.custom_language_handler(current_message, state)
            self.assertEqual(state.value, Onboarding.language_confirm.state)
            self.assertEqual(state.data["language_candidate"], "Ballerina")
            self.assertEqual(state.data["language_confirmation_message_id"], 202)

            old_message = FakeMessage(message_id=101)
            stale_query = FakeCallback("onboarding:language:confirm", old_message)
            await onboarding.confirm_custom_language_callback(stale_query, state)

        save.assert_not_awaited()
        self.assertEqual(state.value, Onboarding.language_confirm.state)
        self.assertEqual(state.data["language_candidate"], "Ballerina")
        self.assertTrue(stale_query.answers[-1][1].get("show_alert"))


    async def test_repeated_confirmation_prompt_updates_the_valid_message_id(self):
        state = FakeState(Onboarding.language_confirm.state)
        state.data = {
            "language_candidate": "Kotlin",
            "language_confirmation_message_id": 100,
        }
        replacement_message = FakeMessage("unrelated text", message_id=303)

        await onboarding.reject_unconfirmed_language_text(replacement_message, state)

        self.assertEqual(state.data["language_confirmation_message_id"], 303)
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            stale_query = FakeCallback(
                "onboarding:language:confirm",
                FakeMessage(message_id=100),
            )
            await onboarding.confirm_custom_language_callback(stale_query, state)
        save.assert_not_awaited()
        self.assertTrue(stale_query.answers[-1][1].get("show_alert"))

    async def test_language_aliases_are_normalized_before_saving(self):
        for alias, expected in (("js", "JavaScript"), ("TS", "TypeScript"), ("py", "Python"), ("golang", "Go"), ("c++", "C++"), ("C#", "C#"), ("pYtHoN", "Python")):
            with self.subTest(alias=alias):
                state = FakeState()
                message = FakeMessage(alias)
                with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
                    await onboarding.language_handler(message, state)
                save.assert_awaited_once_with(42, "primary_language", expected)
                self.assertEqual(state.value, Onboarding.experience.state)

    async def test_canonical_and_persian_language_names_are_recognized(self):
        for language in ("Python", "Rust", "Java", "جاوااسکریپت", "پایتون", "گو"):
            with self.subTest(language=language):
                state = FakeState()
                with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
                    await onboarding.language_handler(FakeMessage(language), state)
                expected = {"جاوااسکریپت": "JavaScript", "پایتون": "Python", "گو": "Go"}.get(language, language)
                save.assert_awaited_once_with(42, "primary_language", expected)

    async def test_unknown_language_is_rejected_and_user_stays_on_language_step(self):
        state = FakeState()
        message = FakeMessage("Cccccc")
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.language_handler(message, state)

        save.assert_not_awaited()
        self.assertEqual(state.value, Onboarding.language.state)
        self.assertIn("زبان دیگر", message.answers[-1][0])

    async def test_custom_language_requires_other_flow_and_accepts_plausible_name(self):
        state = FakeState()
        message = FakeMessage("➕ زبان دیگر")
        await onboarding.request_custom_language(message, state)
        self.assertEqual(state.value, Onboarding.language_custom.state)

        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.custom_language_handler(FakeMessage("Cccccc"), state)
            save.assert_not_awaited()
            await onboarding.custom_language_handler(FakeMessage("Crystal"), state)
        save.assert_awaited_once_with(42, "primary_language", "Crystal")
        self.assertEqual(state.value, Onboarding.experience.state)

    async def test_uncatalogued_language_is_not_saved_until_explicit_confirmation(self):
        state = FakeState(Onboarding.language_custom.state)
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            message = FakeMessage("Ballerina")
            await onboarding.custom_language_handler(message, state)
            save.assert_not_awaited()
            self.assertEqual(state.value, Onboarding.language_confirm.state)
            self.assertIn("Ballerina", message.answers[-1][0])

            query = FakeCallback("onboarding:language:confirm", FakeMessage())
            await onboarding.confirm_custom_language_callback(query, state)

        save.assert_awaited_once_with(42, "primary_language", "Ballerina")
        self.assertEqual(state.value, Onboarding.experience.state)
        self.assertEqual(len(query.answers), 1)

    async def test_custom_language_rejects_keyboard_mash(self):
        state = FakeState(Onboarding.language_custom.state)
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.custom_language_handler(FakeMessage("asdf"), state)
        save.assert_not_awaited()
        self.assertEqual(state.value, Onboarding.language_custom.state)

    async def test_experience_choices_are_saved_before_advancing(self):
        state = FakeState(Onboarding.experience.state)
        message = FakeMessage("🟡 متوسط")
        save = patch.object(onboarding, "update_user_field", AsyncMock())
        save_mock = save.start()
        self.addCleanup(save.stop)

        await onboarding.experience_handler(message, state)

        save_mock.assert_awaited_once_with(42, "experience_level", "mid")
        self.assertEqual(state.value, Onboarding.goal.state)

    async def test_typed_experience_aliases_are_case_insensitive_and_invalid_values_stay_put(self):
        for alias, expected in (("JUNIOR", "junior"), ("Middle", "mid"), ("SEN", "senior"), ("متوسط", "mid")):
            with self.subTest(alias=alias):
                state = FakeState(Onboarding.experience.state)
                with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
                    await onboarding.experience_handler(FakeMessage(alias), state)
                save.assert_awaited_once_with(42, "experience_level", expected)

        state = FakeState(Onboarding.experience.state)
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.experience_handler(FakeMessage("Midddddddddd"), state)
        save.assert_not_awaited()
        self.assertEqual(state.value, Onboarding.experience.state)

    async def test_experience_callbacks_acknowledge_and_validate_each_model_choice(self):
        for value in ("junior", "mid", "senior"):
            with self.subTest(value=value):
                state = FakeState(Onboarding.experience.state)
                query = FakeCallback(f"onboarding:experience:{value}", FakeMessage())
                with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
                    await onboarding.experience_callback(query, state)
                save.assert_awaited_once_with(42, "experience_level", value)
                self.assertEqual(state.value, Onboarding.goal.state)
                self.assertEqual(len(query.answers), 1)

    async def test_stale_and_missing_experience_callbacks_are_acknowledged_without_saving(self):
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            stale = FakeCallback("onboarding:experience:mid", FakeMessage())
            await onboarding.experience_callback(stale, FakeState(Onboarding.goal.state))
            missing = FakeCallback("onboarding:experience:mid", None)
            await onboarding.experience_callback(missing, FakeState(Onboarding.experience.state))

        save.assert_not_awaited()
        self.assertEqual(len(stale.answers), 1)
        self.assertTrue(stale.answers[0][1].get("show_alert"))
        self.assertEqual(len(missing.answers), 1)
        self.assertTrue(missing.answers[0][1].get("show_alert"))

    async def test_repeated_experience_callback_does_not_repeat_profile_transition(self):
        state = FakeState(Onboarding.experience.state)
        query = FakeCallback("onboarding:experience:mid", FakeMessage())
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.experience_callback(query, state)
            await onboarding.experience_callback(query, state)

        save.assert_awaited_once_with(42, "experience_level", "mid")
        self.assertEqual(len(query.answers), 2)

    async def test_database_failure_keeps_current_step_and_offers_retry(self):
        state = FakeState()
        message = FakeMessage("Python")
        save = patch.object(onboarding, "update_user_field", AsyncMock(side_effect=RuntimeError("db failure")))
        save.start()
        self.addCleanup(save.stop)

        await onboarding.language_handler(message, state)

        self.assertEqual(state.value, Onboarding.language.state)
        self.assertIn("دوباره", message.answers[-1][0])

    async def test_field_update_preserves_other_profile_values(self):
        user = await sync_to_async(BotUser.objects.create)(
            telegram_id=99887766,
            primary_language="Python",
            experience_level="mid",
            goal="Build useful tools",
        )
        await onboarding.update_user_field(user.telegram_id, "primary_language", "Rust")
        refreshed = await sync_to_async(BotUser.objects.get)(telegram_id=user.telegram_id)

        self.assertEqual(refreshed.primary_language, "Rust")
        self.assertEqual(refreshed.experience_level, "mid")
        self.assertEqual(refreshed.goal, "Build useful tools")

    async def test_cancel_clears_state_and_returns_main_menu(self):
        state = FakeState(Onboarding.goal.state)
        message = FakeMessage("لغو عملیات")

        await onboarding.cancel_onboarding(message, state)

        self.assertTrue(state.cleared)
        self.assertIsNotNone(message.answers[-1][1].get("reply_markup"))

    async def test_goal_save_completes_profile_and_clears_state(self):
        user = SimpleNamespace(primary_language="Python", experience_level="mid", goal="build tools", username="learner")
        state = FakeState(Onboarding.goal.state)
        message = FakeMessage("build tools")
        save = patch.object(onboarding, "update_user_field", AsyncMock(return_value=user))
        save_mock = save.start()
        self.addCleanup(save.stop)

        await onboarding.goal_handler(message, state)

        save_mock.assert_awaited_once_with(42, "goal", "build tools")
        self.assertTrue(state.cleared)
        self.assertIn("پروفایلت تکمیل شد", message.answers[-1][0])
        self.assertIsNotNone(message.answers[-1][1].get("reply_markup"))

    async def test_broad_goal_requests_clarification_then_persists_supported_meaning(self):
        state = FakeState(Onboarding.goal.state)
        message = FakeMessage("پول")
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.goal_handler(message, state)
            save.assert_not_awaited()
            self.assertEqual(state.value, Onboarding.goal.state)
            self.assertIn("درآمد", message.answers[-1][0])
            await onboarding.goal_handler(FakeMessage("فریلنسری"), state)

        save.assert_awaited_once_with(42, "goal", "درآمد از برنامه‌نویسی از طریق فریلنسری")
        self.assertTrue(state.cleared)

    async def test_general_broad_goal_is_clarified_without_being_rewritten_as_income(self):
        state = FakeState(Onboarding.goal.state)
        message = FakeMessage("یادگیری")
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.goal_handler(message, state)
            save.assert_not_awaited()
        self.assertIn("دقیق‌تر شدن هدفت", message.answers[-1][0])
        self.assertNotIn("درآمد", message.answers[-1][0])
        self.assertEqual((await state.get_data())["goal_clarification_kind"], "general")

    async def test_repeated_broad_clarification_does_not_repeat_the_question_or_save(self):
        state = FakeState(Onboarding.goal.state)
        state.data = {"goal_pending_clarification": "پول", "goal_clarification_kind": "income"}
        message = FakeMessage("پول")
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.goal_handler(message, state)
        save.assert_not_awaited()
        self.assertIn("هنوز مشخص نیست", message.answers[-1][0])

    async def test_long_clarification_is_not_saved_if_combined_goal_exceeds_field_limit(self):
        state = FakeState(Onboarding.goal.state)
        state.data = {"goal_pending_clarification": "پول", "goal_clarification_kind": "income"}
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.goal_handler(FakeMessage("تفصیل " + "الف" * 290), state)
        save.assert_not_awaited()
        self.assertEqual(state.value, Onboarding.goal.state)

    async def test_predefined_and_meaningful_custom_goals_are_supported(self):
        user = SimpleNamespace(primary_language="Python", experience_level="mid", goal="", username="learner")
        for value, expected in (("پروژه واقعی", "ساخت پروژه‌های واقعی"), ("Build a browser extension", "Build a browser extension")):
            with self.subTest(value=value):
                state = FakeState(Onboarding.goal.state)
                with patch.object(onboarding, "update_user_field", AsyncMock(return_value=user)) as save:
                    await onboarding.goal_handler(FakeMessage(value), state)
                save.assert_awaited_once_with(42, "goal", expected)
                self.assertTrue(state.cleared)

    async def test_empty_goal_is_rejected_without_saving(self):
        state = FakeState(Onboarding.goal.state)
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.goal_handler(FakeMessage("  "), state)
        save.assert_not_awaited()
        self.assertEqual(state.value, Onboarding.goal.state)

    async def test_goal_database_failure_keeps_state_and_does_not_report_success(self):
        state = FakeState(Onboarding.goal.state)
        message = FakeMessage("Build a useful CLI")
        with patch.object(onboarding, "update_user_field", AsyncMock(side_effect=RuntimeError("db failure"))):
            await onboarding.goal_handler(message, state)
        self.assertEqual(state.value, Onboarding.goal.state)
        self.assertIn("ذخیرهٔ هدف انجام نشد", message.answers[-1][0])
        self.assertNotIn("پروفایلت تکمیل شد", message.answers[-1][0])
        self.assertEqual(
            message.answers[-1][1]["reply_markup"].inline_keyboard[0][0].callback_data,
            "onboarding:goal:retry",
        )

    async def test_goal_retry_callback_retries_once_and_becomes_stale_after_success(self):
        user = SimpleNamespace(primary_language="Python", experience_level="mid", goal="Build a CLI", username="learner")
        state = FakeState(Onboarding.goal.state)
        state.data = {"goal_retry_value": "Build a CLI"}
        query = FakeCallback("onboarding:goal:retry", FakeMessage())
        with patch.object(onboarding, "update_user_field", AsyncMock(return_value=user)) as save:
            await onboarding.retry_goal_save_callback(query, state)
            await onboarding.retry_goal_save_callback(query, state)

        save.assert_awaited_once_with(42, "goal", "Build a CLI")
        self.assertTrue(state.cleared)
        self.assertEqual(len(query.answers), 2)
        self.assertTrue(query.answers[1][1].get("show_alert"))

    async def test_new_goal_input_invalidates_an_older_retry_callback(self):
        state = FakeState(Onboarding.goal.state)
        state.data = {"goal_retry_value": "Old goal"}
        with patch.object(onboarding, "update_user_field", AsyncMock()) as save:
            await onboarding.goal_handler(FakeMessage("پول"), state)
            await onboarding.retry_goal_save_callback(
                FakeCallback("onboarding:goal:retry", FakeMessage()),
                state,
            )

        save.assert_not_awaited()
        self.assertIsNone(state.data["goal_retry_value"])

    async def test_back_navigation_preserves_onboarding_and_returns_to_experience(self):
        state = FakeState(Onboarding.goal.state)
        message = FakeMessage("بازگشت")
        await onboarding.back_to_experience(message, state)
        self.assertEqual(state.value, Onboarding.experience.state)
        self.assertEqual(message.answers[-1][1].get("parse_mode"), "HTML")


if __name__ == "__main__":
    unittest.main()