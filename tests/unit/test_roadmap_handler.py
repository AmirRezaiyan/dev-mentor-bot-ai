import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from asgiref.sync import sync_to_async
from tests import support
from bot.handlers import roadmap as roadmap_handler
from bot.models import BotUser, LearningRoadmap, LearningSkill, RoadmapNode
from bot.states import Onboarding, RoadmapSetup


class FakeState:
    def __init__(self):
        self.value = None
        self.data = {}

    async def get_state(self):
        return self.value

    async def set_state(self, value):
        self.value = value.state

    async def update_data(self, **values):
        self.data.update(values)

    async def get_data(self):
        return dict(self.data)

    async def clear(self):
        self.value = None
        self.data.clear()


class FakeMessage:
    def __init__(self, user_id, message_id=100):
        self.from_user = SimpleNamespace(id=user_id)
        self.message_id = message_id
        self.answers = []
        self.edits = []

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))
        return self

    async def edit_text(self, text, **kwargs):
        self.edits.append((text, kwargs))


class FakeCallback:
    def __init__(self, data, message, user_id):
        self.data = data
        self.message = message
        self.from_user = SimpleNamespace(id=user_id)
        self.answers = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs))


class RoadmapHandlerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = BotUser.objects.create(
            telegram_id=uuid.uuid4().int % 9_000_000_000 + 1_000_000,
            primary_language="Python",
            experience_level="mid",
            goal="Django backend developer",
        )

    async def _create_active_roadmap(self):
        roadmap = await sync_to_async(LearningRoadmap.objects.create)(
            user=self.user,
            target_role="Django backend developer",
            template_key="django_backend",
            template_version=1,
        )
        skill = await sync_to_async(LearningSkill.objects.create)(
            key=f"handler_skill_{uuid.uuid4().hex[:12]}",
            name="Handler skill",
            category="testing",
        )
        node = await sync_to_async(RoadmapNode.objects.create)(
            roadmap=roadmap,
            skill=skill,
            node_key="handler_stage",
            title="Handler stage",
            description="Practice this stage.",
            objectives=["Build a small feature"],
            position=0,
            difficulty="medium",
            status="available",
        )
        return roadmap, node

    async def test_empty_roadmap_starts_known_skill_confirmation_without_reasking_profile(self):
        state = FakeState()
        message = FakeMessage(self.user.telegram_id)

        await roadmap_handler.roadmap_handler(message, state)

        self.assertEqual(state.value, RoadmapSetup.confirming_known_skills.state)
        self.assertEqual(state.data["template_key"], "django_backend")
        self.assertIn("هدف:", message.answers[-1][0])
        self.assertNotIn("زبان برنامه‌نویسی‌ات را بنویس", message.answers[-1][0])

    async def test_roadmap_completed_skills_are_not_preselected_as_self_reported(self):
        skill = await sync_to_async(LearningSkill.objects.create)(
            key=f"completed_skill_{uuid.uuid4().hex[:12]}",
            name="Previously completed skill",
            category="testing",
        )
        await sync_to_async(__import__("bot.models", fromlist=["BotUserSkill"]).BotUserSkill.objects.create)(
            user=self.user, skill=skill, source="roadmap_completed"
        )

        known_keys = await roadmap_handler._get_known_skill_keys(self.user.pk)

        self.assertNotIn(skill.key, known_keys)

    async def test_known_skill_selection_and_initial_generation(self):
        state = FakeState()
        message = FakeMessage(self.user.telegram_id)
        await roadmap_handler.roadmap_handler(message, state)
        query = FakeCallback("roadmap:skill:python_fundamentals", message, self.user.telegram_id)
        await roadmap_handler.toggle_known_skill_callback(query, state)
        self.assertIn("python_fundamentals", state.data["selected_skill_keys"])

        async def create_roadmap(*args, **kwargs):
            roadmap, _ = await self._create_active_roadmap()
            return roadmap

        with patch.object(roadmap_handler, "create_or_replace_roadmap", new=AsyncMock(side_effect=create_roadmap)) as create:
            generate = FakeCallback("roadmap:generate", message, self.user.telegram_id)
            await roadmap_handler.generate_roadmap_callback(generate, state)

        self.assertEqual(state.value, None)
        self.assertEqual(create.await_args.kwargs["known_skill_keys"], {"python_fundamentals"})
        self.assertIn("مسیر یادگیری", message.edits[-1][0])

    async def test_node_can_be_started_then_completed_through_callbacks(self):
        roadmap, node = await self._create_active_roadmap()
        message = FakeMessage(self.user.telegram_id)
        start = FakeCallback(f"roadmap:start:{roadmap.pk}:{node.pk}", message, self.user.telegram_id)

        await roadmap_handler.start_roadmap_node_callback(start)

        await sync_to_async(node.refresh_from_db)()
        self.assertEqual(node.status, "in_progress")
        self.assertIn(f"roadmap:complete:{roadmap.pk}:{node.pk}", [
            button.callback_data
            for row in message.edits[-1][1]["reply_markup"].inline_keyboard
            for button in row
        ])

        complete = FakeCallback(f"roadmap:complete:{roadmap.pk}:{node.pk}", message, self.user.telegram_id)
        await roadmap_handler.complete_roadmap_node_callback(complete)
        await sync_to_async(node.refresh_from_db)()
        self.assertEqual(node.status, "completed")

    async def test_owner_can_open_roadmap_node_details(self):
        roadmap, node = await self._create_active_roadmap()
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(f"roadmap:node:{roadmap.pk}:{node.pk}", message, self.user.telegram_id)

        await roadmap_handler.roadmap_node_callback(query)

        self.assertFalse(query.answers[-1][1].get("show_alert", False))
        self.assertIn("Handler skill", message.edits[-1][0])

    async def test_outdated_or_other_users_node_callbacks_are_rejected(self):
        roadmap, node = await self._create_active_roadmap()
        message = FakeMessage(self.user.telegram_id)
        other_user = uuid.uuid4().int % 9_000_000_000 + 1_000_000
        query = FakeCallback(f"roadmap:node:{roadmap.pk}:{node.pk}", message, other_user)

        await roadmap_handler.roadmap_node_callback(query)

        self.assertTrue(query.answers[-1][1].get("show_alert"))
        await sync_to_async(node.refresh_from_db)()
        self.assertEqual(node.status, "available")

    async def test_stale_roadmap_cancel_does_not_clear_an_unrelated_fsm_state(self):
        state = FakeState()
        await state.set_state(Onboarding.language)
        await state.update_data(language_candidate="Python")
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback("roadmap:cancel_setup", message, self.user.telegram_id)

        await roadmap_handler.cancel_roadmap_setup_callback(query, state)

        self.assertEqual(state.value, Onboarding.language.state)
        self.assertEqual(state.data["language_candidate"], "Python")
        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(message.answers)

    async def test_old_setup_keyboard_cannot_cancel_a_new_setup_in_same_fsm_state(self):
        state = FakeState()
        await state.set_state(RoadmapSetup.confirming_known_skills)
        await state.update_data(
            template_key="django_backend",
            selected_skill_keys=["python_fundamentals"],
            setup_message_id=200,
        )
        old_message = FakeMessage(self.user.telegram_id, message_id=199)
        query = FakeCallback("roadmap:cancel_setup", old_message, self.user.telegram_id)

        await roadmap_handler.cancel_roadmap_setup_callback(query, state)

        self.assertEqual(state.value, RoadmapSetup.confirming_known_skills.state)
        self.assertEqual(state.data["selected_skill_keys"], ["python_fundamentals"])
        self.assertEqual(state.data["setup_message_id"], 200)
        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(old_message.answers)

    async def test_old_skill_keyboard_cannot_change_new_setup_selection(self):
        state = FakeState()
        await state.set_state(RoadmapSetup.confirming_known_skills)
        await state.update_data(
            template_key="django_backend",
            selected_skill_keys=[],
            setup_message_id=200,
        )
        old_message = FakeMessage(self.user.telegram_id, message_id=199)
        query = FakeCallback("roadmap:skill:python_fundamentals", old_message, self.user.telegram_id)

        await roadmap_handler.toggle_known_skill_callback(query, state)

        self.assertEqual(state.data["selected_skill_keys"], [])
        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(old_message.edits)

    async def test_old_generate_button_cannot_submit_a_new_setup(self):
        state = FakeState()
        await state.set_state(RoadmapSetup.confirming_known_skills)
        await state.update_data(
            template_key="django_backend",
            selected_skill_keys=["python_fundamentals"],
            setup_message_id=200,
        )
        old_message = FakeMessage(self.user.telegram_id, message_id=199)
        query = FakeCallback("roadmap:generate", old_message, self.user.telegram_id)

        with patch.object(roadmap_handler, "create_or_replace_roadmap", new=AsyncMock()) as create:
            await roadmap_handler.generate_roadmap_callback(query, state)

        create.assert_not_awaited()
        self.assertEqual(state.value, RoadmapSetup.confirming_known_skills.state)
        self.assertEqual(state.data["selected_skill_keys"], ["python_fundamentals"])
        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(old_message.answers)

    async def test_active_roadmap_setup_can_be_cancelled(self):
        state = FakeState()
        await state.set_state(RoadmapSetup.confirming_known_skills)
        await state.update_data(template_key="django_backend")
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback("roadmap:cancel_setup", message, self.user.telegram_id)

        await roadmap_handler.cancel_roadmap_setup_callback(query, state)

        self.assertIsNone(state.value)
        self.assertEqual(state.data, {})
        self.assertIn("ساخت مسیر لغو شد", message.answers[-1][0])

    async def test_update_requires_confirmation_before_skill_setup(self):
        roadmap, _ = await self._create_active_roadmap()
        state = FakeState()
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(f"roadmap:update:{roadmap.pk}", message, self.user.telegram_id)
        await roadmap_handler.request_roadmap_update_callback(query)
        confirm_data = message.edits[-1][1]["reply_markup"].inline_keyboard[0][0].callback_data
        self.assertEqual(confirm_data, f"roadmap:confirm_update:{roadmap.pk}")

        confirm = FakeCallback(confirm_data, message, self.user.telegram_id)
        await roadmap_handler.confirm_roadmap_update_callback(confirm, state)
        self.assertEqual(state.value, RoadmapSetup.confirming_known_skills.state)
        self.assertEqual(state.data["replacement_roadmap_id"], roadmap.pk)

    async def test_valid_page_callback_renders_active_roadmap(self):
        roadmap, _ = await self._create_active_roadmap()
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(f"roadmap:page:{roadmap.pk}:0", message, self.user.telegram_id)

        await roadmap_handler.roadmap_page_callback(query)

        self.assertFalse(query.answers[-1][1].get("show_alert", False))
        self.assertIn("مسیر یادگیری", message.edits[-1][0])


if __name__ == "__main__":
    unittest.main()
