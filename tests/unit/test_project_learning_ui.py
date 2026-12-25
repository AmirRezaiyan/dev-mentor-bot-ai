import unittest
from types import SimpleNamespace

from tests import support
from bot.project_templates import TEMPLATES, get_template
from bot.ui.keyboards import (
    project_catalog_keyboard,
    project_history_keyboard,
    project_milestone_keyboard,
    project_evidence_type_keyboard,
    project_overview_keyboard,
    project_template_keyboard,
)
from bot.ui.messages import (
    MAX_MESSAGE_LENGTH,
    format_project_catalog,
    format_project_milestone,
    format_project_evidence_prompt,
    format_user_projects,
    format_project_overview,
    format_project_template,
)


class ProjectLearningUITests(unittest.TestCase):
    def test_project_catalog_and_template_keyboards_are_actionable(self):
        template = get_template("backend_task_api")
        catalog = project_catalog_keyboard((template,), ())
        callbacks = [button.callback_data for row in catalog.inline_keyboard for button in row]
        self.assertIn("pbl:template:backend_task_api", callbacks)
        self.assertIn("pbl:history:0", callbacks)

        detail = project_template_keyboard(template.key)
        callbacks = [button.callback_data for row in detail.inline_keyboard for button in row]
        self.assertEqual(callbacks, ["pbl:start:backend_task_api", "pbl:catalog"])
        for template in TEMPLATES.values():
            template_callbacks = [
                button.callback_data
                for row in project_template_keyboard(template.key).inline_keyboard
                for button in row
            ]
            self.assertTrue(
                all(len(value.encode("utf-8")) <= 64 for value in template_callbacks)
            )

    def test_project_history_keyboard_and_message_pagination_stay_in_sync(self):
        projects = [
            SimpleNamespace(
                pk=index,
                title=f"History {index}",
                status="completed",
                milestones=SimpleNamespace(all=lambda: []),
            )
            for index in range(5, 10)
        ]
        keyboard = project_history_keyboard(
            projects,
            offset=5,
            total_count=10,
            page_size=5,
        )
        callbacks = [button.callback_data for row in keyboard.inline_keyboard for button in row]
        self.assertIn("pbl:project:5", callbacks)
        self.assertIn("pbl:history:0", callbacks)
        self.assertNotIn("pbl:history:10", callbacks)

        rendered = format_user_projects(
            projects,
            offset=5,
            total_count=10,
            page_size=5,
        )
        self.assertIn("صفحهٔ ۲ از ۲", rendered)
        self.assertIn("\n", rendered)
        self.assertNotIn(r"\n", rendered)
        self.assertIn("History 9", rendered)
        self.assertLess(len(rendered), MAX_MESSAGE_LENGTH)

    def test_project_overview_and_milestone_keyboards_follow_state(self):
        pending = SimpleNamespace(pk=11, title="Plan", status="pending")
        active = SimpleNamespace(pk=12, title="Build", status="in_progress")
        project = SimpleNamespace(
            pk=7,
            milestones=SimpleNamespace(all=lambda: [pending, active]),
        )
        overview = project_overview_keyboard(project)
        callbacks = [button.callback_data for row in overview.inline_keyboard for button in row]
        self.assertEqual(
            callbacks,
            ["pbl:milestone:7:11", "pbl:milestone:7:12", "pbl:history:0"],
        )

        pending_markup = project_milestone_keyboard(7, pending, can_start=True)
        locked_markup = project_milestone_keyboard(7, pending, can_start=False)
        active_markup = project_milestone_keyboard(7, active)
        self.assertEqual(
            pending_markup.inline_keyboard[0][0].callback_data,
            "pbl:start_milestone:7:11",
        )
        self.assertEqual(
            [button.callback_data for row in locked_markup.inline_keyboard for button in row],
            ["pbl:project:7"],
        )
        self.assertEqual(
            active_markup.inline_keyboard[0][0].callback_data,
            "pbl:submit_milestone:7:12",
        )

    def test_project_overview_marks_future_milestones_as_locked(self):
        milestones = [
            SimpleNamespace(pk=1, title="First", status="in_progress"),
            SimpleNamespace(pk=2, title="Second", status="pending"),
            SimpleNamespace(pk=3, title="Third", status="pending"),
        ]
        project = SimpleNamespace(
            pk=9,
            milestones=SimpleNamespace(all=lambda: milestones),
        )

        markup = project_overview_keyboard(project)
        labels = [row[0].text for row in markup.inline_keyboard[:3]]

        self.assertIn("▶ First", labels[0])
        self.assertIn("🔒 Second", labels[1])
        self.assertIn("🔒 Third", labels[2])

    def test_project_catalog_template_and_progress_messages_escape_dynamic_values(self):
        template = get_template("backend_task_api")
        project = SimpleNamespace(
            pk=7,
            title="<Project & API>",
            description="<unsafe description>",
            language="Python",
            status="active",
            completed_at=None,
            milestones=SimpleNamespace(all=lambda: []),
        )
        catalog = format_project_catalog((template,), ())
        template_text = format_project_template(template)
        overview = format_project_overview(project)
        self.assertIn("ثبت مدرک", catalog)
        self.assertIn("Task Management REST API", template_text)
        self.assertIn("&lt;Project &amp; API&gt;", overview)
        self.assertNotIn("<Project", overview)
        self.assertLess(len(catalog), MAX_MESSAGE_LENGTH)
        self.assertLess(len(template_text), MAX_MESSAGE_LENGTH)
        self.assertLess(len(overview), MAX_MESSAGE_LENGTH)

    def test_maximum_sized_project_template_and_milestone_messages_fit_telegram(self):
        from dataclasses import replace
        template = get_template("backend_task_api")
        large_milestone = replace(
            template.milestones[0],
            title="M" * 160,
            description="D" * 1200,
            deliverable="X" * 500,
            acceptance_criteria=tuple("C" * 300 for _ in range(6)),
        )
        large_template = replace(
            template,
            title="T" * 160,
            description="D" * 2000,
            milestones=tuple(
                replace(large_milestone, key=f"stage_{index}")
                for index in range(12)
            ),
        )
        template_message = format_project_template(large_template)
        self.assertLessEqual(len(template_message), MAX_MESSAGE_LENGTH)
        self.assertIn("مرحلهٔ دیگر", template_message)
        self.assertIn("\n", template_message)
        self.assertNotIn(r"\n", template_message)

        project = SimpleNamespace(title="P" * 160)
        milestone = SimpleNamespace(
            title="M" * 160,
            description="D" * 1200,
            deliverable="X" * 500,
            acceptance_criteria=["C" * 300 for _ in range(6)],
            status="completed",
            evidence="E" * 1500,
        )
        milestone_message = format_project_milestone(project, milestone)
        self.assertLessEqual(len(milestone_message), MAX_MESSAGE_LENGTH)

    def test_evidence_type_keyboard_and_edit_action_are_available(self):
        completed = SimpleNamespace(pk=12, title="Build", status="completed")
        markup = project_milestone_keyboard(7, completed)
        callbacks = [button.callback_data for row in markup.inline_keyboard for button in row]
        self.assertIn("pbl:edit_evidence:7:12", callbacks)

        choices = project_evidence_type_keyboard(7, 12, editing=True)
        choice_callbacks = [button.callback_data for row in choices.inline_keyboard for button in row]
        self.assertIn("pbl:ed:7:12:r", choice_callbacks)
        self.assertIn("pbl:ed:7:12:d", choice_callbacks)
        self.assertIn("pbl:ed:7:12:t", choice_callbacks)
        self.assertTrue(all(len(value.encode("utf-8")) <= 64 for value in choice_callbacks))

    def test_evidence_prompt_is_specific_and_warns_about_secrets(self):
        milestone = SimpleNamespace(
            title="Add authentication",
            evidence_guidance="Share the repository link and explain the authorization checks.",
        )
        prompt = format_project_evidence_prompt(milestone, "repository")
        self.assertIn("مخزن یا Commit", prompt)
        self.assertIn("authorization checks", prompt)
        self.assertIn("کلید API", prompt)

        edit_prompt = format_project_evidence_prompt(milestone, "text", is_editing=True)
        self.assertIn("جایگزین مدرک قبلی", edit_prompt)
        self.assertIn("وضعیت و تاریخ تکمیل", edit_prompt)

    def test_project_template_levels_are_localized(self):
        template = SimpleNamespace(
            title="Project",
            description="Project description",
            language="Python",
            recommended_levels=("junior", "mid", "senior"),
            estimated_hours=10,
            milestones=(),
        )
        rendered = format_project_template(template)
        self.assertIn("تازه‌کار (Junior)", rendered)
        self.assertIn("متوسط (Mid)", rendered)
        self.assertIn("پیشرفته (Senior)", rendered)

    def test_milestone_message_escapes_evidence_and_includes_acceptance_criteria(self):
        project = SimpleNamespace(title="<Private Project>")
        milestone = SimpleNamespace(
            title="<Milestone>",
            description="<script>alert(1)</script>",
            deliverable="A <safe> deliverable",
            acceptance_criteria=["<criterion>"],
            status="completed",
            evidence="<private evidence & link>",
        )
        rendered = format_project_milestone(project, milestone)
        self.assertIn("&lt;Private Project&gt;", rendered)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)
        self.assertIn("&lt;criterion&gt;", rendered)
        self.assertIn("&lt;private evidence &amp; link&gt;", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertLess(len(rendered), MAX_MESSAGE_LENGTH)


if __name__ == "__main__":
    unittest.main()
