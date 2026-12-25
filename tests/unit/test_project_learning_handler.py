import unittest
import uuid
from types import SimpleNamespace

from asgiref.sync import sync_to_async
from django.utils import timezone
from tests import support
from bot.handlers import project_learning as project_handler
from bot.models import BotUser, ProjectMilestone, UserProject
from bot.states import ProjectEvidenceSubmission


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
    def __init__(self, user_id, message_id=100, text=None):
        self.from_user = SimpleNamespace(id=user_id)
        self.message_id = message_id
        self.text = text
        self.answers = []
        self.edits = []
        self.reply_markup = None

    async def answer(self, text, **kwargs):
        self.answers.append((text, kwargs))
        self.reply_markup = kwargs.get("reply_markup")
        return self

    async def edit_text(self, text, **kwargs):
        self.edits.append((text, kwargs))
        self.reply_markup = kwargs.get("reply_markup")
        return self

    async def edit_reply_markup(self, **kwargs):
        self.reply_markup = kwargs.get("reply_markup")


class FakeCallback:
    def __init__(self, data, message, user_id):
        self.data = data
        self.message = message
        self.from_user = SimpleNamespace(id=user_id)
        self.answers = []

    async def answer(self, text=None, **kwargs):
        self.answers.append((text, kwargs))


class ProjectLearningHandlerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = BotUser.objects.create(
            telegram_id=uuid.uuid4().int % 9_000_000_000 + 1_000_000,
            primary_language="Python",
            experience_level="mid",
            goal="Backend developer",
        )
        self.other_user = BotUser.objects.create(
            telegram_id=uuid.uuid4().int % 9_000_000_000 + 1_000_000,
            primary_language="Python",
            experience_level="junior",
            goal="Learn Python",
        )

    async def _first_milestone(self, project):
        return await sync_to_async(
            lambda: ProjectMilestone.objects.filter(project_id=project.pk).first()
        )()

    async def _all_milestones(self, project):
        return await sync_to_async(
            lambda: list(ProjectMilestone.objects.filter(project_id=project.pk))
        )()

    async def _project_count(self, *, status=None):
        def count():
            queryset = UserProject.objects.filter(user_id=self.user.pk)
            if status is not None:
                queryset = queryset.filter(status=status)
            return queryset.count()
        return await sync_to_async(count)()

    async def _project_exists(self):
        return await sync_to_async(
            lambda: UserProject.objects.filter(user_id=self.user.pk).exists()
        )()

    async def _create_project(self):
        return await sync_to_async(project_handler.start_project_sync)(
            self.user.telegram_id,
            "backend_task_api",
        )

    async def test_project_catalog_lists_templates_for_profile_language(self):
        message = FakeMessage(self.user.telegram_id)

        await project_handler.projects_handler(message)

        self.assertIn("یادگیری مبتنی بر پروژه", message.answers[-1][0])
        callbacks = [
            button.callback_data
            for row in message.reply_markup.inline_keyboard
            for button in row
        ]
        self.assertIn("pbl:template:backend_task_api", callbacks)
        self.assertIn("pbl:template:django_rest_api", callbacks)

    async def test_project_start_creates_a_personal_workspace(self):
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback("pbl:start:backend_task_api", message, self.user.telegram_id)

        await project_handler.project_start_callback(query, FakeState())

        self.assertEqual(await self._project_count(status="active"), 1)
        self.assertIn("Task Management REST API", message.edits[-1][0])

    async def test_project_history_paginates_beyond_first_five_entries(self):
        def create_history():
            now = timezone.now()
            for index in range(6):
                UserProject.objects.create(
                    user_id=self.user.pk,
                    template_key=f"handler_history_{index}",
                    template_version=1,
                    title=f"History {index + 1}",
                    description="Completed history entry.",
                    language="Python",
                    status="completed",
                    project_snapshot={},
                    completed_at=now,
                )
        await sync_to_async(create_history)()

        message = FakeMessage(self.user.telegram_id)
        await project_handler.my_projects_handler(message)

        self.assertIn("پروژه‌های من", message.answers[-1][0])
        callbacks = [
            button.callback_data
            for row in message.reply_markup.inline_keyboard
            for button in row
        ]
        self.assertIn("pbl:history:5", callbacks)

        query = FakeCallback("pbl:history:5", message, self.user.telegram_id)
        await project_handler.project_history_page_callback(query)

        self.assertFalse(query.answers[-1][1].get("show_alert", False))
        self.assertIn("History 1", message.edits[-1][0])
        callbacks = [
            button.callback_data
            for row in message.reply_markup.inline_keyboard
            for button in row
        ]
        self.assertIn("pbl:history:0", callbacks)
        self.assertNotIn("pbl:history:10", callbacks)

    async def test_other_user_cannot_open_an_existing_project(self):
        project = await self._create_project()
        message = FakeMessage(self.other_user.telegram_id)
        query = FakeCallback(f"pbl:project:{project.pk}", message, self.other_user.telegram_id)

        await project_handler.open_project_callback(query)

        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(message.edits)

    async def test_other_user_cannot_open_a_milestone_detail(self):
        project = await self._create_project()
        milestone = await self._first_milestone(project)
        message = FakeMessage(self.other_user.telegram_id)
        query = FakeCallback(
            f"pbl:milestone:{project.pk}:{milestone.pk}",
            message,
            self.other_user.telegram_id,
        )

        await project_handler.open_project_milestone_callback(query)

        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(message.edits)

    async def test_stale_milestone_callback_cannot_skip_previous_steps(self):
        project = await self._create_project()
        milestones = await self._all_milestones(project)
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(
            f"pbl:start_milestone:{project.pk}:{milestones[1].pk}",
            message,
            self.user.telegram_id,
        )

        await project_handler.start_project_milestone_callback(query, FakeState())

        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertEqual(
            query.answers[-1][0],
            "برای شروع این مرحله، ابتدا مرحله‌های قبلی را تکمیل کن.",
        )
        await sync_to_async(milestones[1].refresh_from_db)()
        self.assertEqual(milestones[1].status, "pending")


    async def test_user_can_start_the_current_milestone_from_telegram_callback(self):
        project = await self._create_project()
        milestone = await self._first_milestone(project)
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(
            f"pbl:start_milestone:{project.pk}:{milestone.pk}",
            message,
            self.user.telegram_id,
        )

        await project_handler.start_project_milestone_callback(query, FakeState())

        await sync_to_async(milestone.refresh_from_db)()
        self.assertEqual(milestone.status, "in_progress")
        self.assertFalse(query.answers[-1][1].get("show_alert", False))
        self.assertIn("مرحله:", message.edits[-1][0])

    async def test_user_can_submit_evidence_and_unlock_next_milestone(self):
        project = await self._create_project()
        milestone = await self._first_milestone(project)
        await sync_to_async(project_handler.start_project_milestone_sync)(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
        )
        state = FakeState()
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback(
            f"pbl:submit_milestone:{project.pk}:{milestone.pk}",
            message,
            self.user.telegram_id,
        )

        await project_handler.request_project_milestone_evidence_callback(query, state)
        self.assertIsNone(state.value)
        selection = FakeCallback(
            f"pbl:ev:{project.pk}:{milestone.pk}:t",
            message,
            self.user.telegram_id,
        )
        await project_handler.select_project_evidence_type_callback(selection, state)
        self.assertEqual(state.value, ProjectEvidenceSubmission.awaiting_evidence.state)

        evidence_message = FakeMessage(
            self.user.telegram_id,
            text="Defined the task resources, endpoint methods, validation rules, and error responses.",
        )
        await project_handler.submit_project_milestone_evidence(evidence_message, state)

        await sync_to_async(milestone.refresh_from_db)()
        self.assertEqual(milestone.status, "completed")
        self.assertIsNone(state.value)
        self.assertIn("مرحلهٔ بعدی حالا در دسترس است", evidence_message.answers[-1][0])

    async def test_user_can_replace_evidence_for_a_completed_milestone(self):
        project = await self._create_project()
        milestone = await self._first_milestone(project)
        await sync_to_async(project_handler.start_project_milestone_sync)(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
        )
        await sync_to_async(project_handler.complete_project_milestone_sync)(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
            "Defined the task resources, endpoint methods, validation rules, and error responses.",
            "text",
        )
        await sync_to_async(milestone.refresh_from_db)()
        completed_at = milestone.completed_at

        state = FakeState()
        message = FakeMessage(self.user.telegram_id)
        edit_query = FakeCallback(
            f"pbl:edit_evidence:{project.pk}:{milestone.pk}",
            message,
            self.user.telegram_id,
        )
        await project_handler.request_project_evidence_edit_callback(edit_query)
        selection = FakeCallback(
            f"pbl:ed:{project.pk}:{milestone.pk}:r",
            message,
            self.user.telegram_id,
        )
        await project_handler.select_project_evidence_type_callback(selection, state)
        evidence_message = FakeMessage(
            self.user.telegram_id,
            text="https://github.com/acme/task-api",
        )
        await project_handler.submit_project_milestone_evidence(evidence_message, state)

        await sync_to_async(milestone.refresh_from_db)()
        self.assertEqual(milestone.evidence_type, "repository")
        self.assertEqual(milestone.evidence, "https://github.com/acme/task-api")
        self.assertEqual(milestone.status, "completed")
        self.assertEqual(milestone.completed_at, completed_at)
        self.assertIn("مدرک این مرحله به‌روزرسانی شد", evidence_message.answers[-1][0])

    async def test_invalid_evidence_keeps_the_submission_state_active(self):
        project = await self._create_project()
        milestone = await self._first_milestone(project)
        await sync_to_async(project_handler.start_project_milestone_sync)(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
        )
        state = FakeState()
        await state.set_state(ProjectEvidenceSubmission.awaiting_evidence)
        await state.update_data(project_id=project.pk, milestone_id=milestone.pk)
        message = FakeMessage(self.user.telegram_id, text="too short")

        await project_handler.submit_project_milestone_evidence(message, state)

        self.assertEqual(state.value, ProjectEvidenceSubmission.awaiting_evidence.state)
        self.assertIn("خیلی کوتاه", message.answers[-1][0])

    async def test_user_can_cancel_evidence_submission_without_completing_milestone(self):
        project = await self._create_project()
        milestone = await self._first_milestone(project)
        state = FakeState()
        await state.set_state(ProjectEvidenceSubmission.awaiting_evidence)
        await state.update_data(project_id=project.pk, milestone_id=milestone.pk)
        message = FakeMessage(self.user.telegram_id, text="/cancel")

        await project_handler.cancel_project_evidence_submission(message, state)

        self.assertIsNone(state.value)
        self.assertEqual(milestone.status, "pending")
        self.assertIn("لغو شد", message.answers[-1][0])

    async def test_project_template_callback_rejects_template_for_another_language(self):
        self.user.primary_language = "JavaScript"
        await sync_to_async(self.user.save)(update_fields=("primary_language",))
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback("pbl:template:django_rest_api", message, self.user.telegram_id)

        await project_handler.project_template_callback(query)

        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(message.edits)

    async def test_catalog_button_cannot_replace_an_active_evidence_submission(self):
        state = FakeState()
        await state.set_state(ProjectEvidenceSubmission.awaiting_evidence)
        message = FakeMessage(self.user.telegram_id)
        query = FakeCallback("pbl:start:backend_task_api", message, self.user.telegram_id)

        await project_handler.project_start_callback(query, state)

        self.assertTrue(query.answers[-1][1].get("show_alert"))
        self.assertFalse(await self._project_exists())


if __name__ == "__main__":
    unittest.main()
