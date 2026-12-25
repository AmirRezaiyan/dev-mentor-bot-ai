import unittest
import uuid
from dataclasses import replace
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.utils import timezone
from tests import support
from bot.models import BotUser, ProjectMilestone, UserProject
from bot.project_templates import get_template
from bot.services.project_learning_service import (
    ProjectNotFoundError,
    ProjectTransitionError,
    complete_project_milestone_sync,
    get_available_project_templates_sync,
    get_project_sync,
    get_user_projects_sync,
    get_user_projects_page_sync,
    start_project_milestone_sync,
    start_project_sync,
    replace_project_milestone_evidence_sync,
)


class ProjectLearningServiceTests(unittest.TestCase):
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

    def _start(self, key="backend_task_api"):
        return start_project_sync(self.user.telegram_id, key)

    def test_active_project_keeps_its_snapshot_when_a_template_is_revised(self):
        original = self._start()
        original_snapshot = dict(original.project_snapshot)
        original_first_milestone = original.milestones.first()

        original_template = get_template("backend_task_api")
        revised_template = replace(
            original_template,
            version=original_template.version + 1,
            title="Task Management REST API v2",
            milestones=(
                replace(
                    original_template.milestones[0],
                    title="Revised API contract stage",
                ),
                *original_template.milestones[1:],
            ),
        )

        with patch(
            "bot.services.project_learning_service.get_template",
            return_value=revised_template,
        ):
            resumed = start_project_sync(self.user.telegram_id, "backend_task_api")

        self.assertEqual(resumed.pk, original.pk)
        self.assertEqual(resumed.template_version, original_template.version)
        self.assertEqual(resumed.project_snapshot, original_snapshot)
        original_first_milestone.refresh_from_db()
        self.assertNotEqual(original_first_milestone.title, "Revised API contract stage")

        for milestone in original.milestones.all():
            start_project_milestone_sync(self.user.telegram_id, original.pk, milestone.pk)
            complete_project_milestone_sync(
                self.user.telegram_id,
                original.pk,
                milestone.pk,
                f"Completed {milestone.title.lower()} and verified its acceptance criteria.",
            )

        with patch(
            "bot.services.project_learning_service.get_template",
            return_value=revised_template,
        ):
            new_project = start_project_sync(self.user.telegram_id, "backend_task_api")

        self.assertNotEqual(new_project.pk, original.pk)
        self.assertEqual(new_project.template_version, revised_template.version)
        self.assertEqual(new_project.title, "Task Management REST API v2")
        self.assertEqual(
            new_project.milestones.first().title,
            "Revised API contract stage",
        )

    def test_project_start_is_idempotent_and_creates_a_persistent_snapshot(self):
        first = self._start()
        second = self._start()

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(first.status, "active")
        self.assertEqual(first.project_snapshot["template_version"], get_template("backend_task_api").version)
        self.assertEqual(first.language, "Python")
        self.assertEqual(first.milestones.count(), 5)
        self.assertEqual(
            first.milestones.first().evidence_guidance,
            get_template("backend_task_api").milestones[0].evidence_guidance,
        )
        self.assertEqual(UserProject.objects.filter(user=self.user, status="active").count(), 1)

    def test_user_project_list_and_detail_are_scoped_to_the_owner(self):
        project = self._start()

        self.assertEqual([item.pk for item in get_user_projects_sync(self.user.telegram_id)], [project.pk])
        self.assertEqual(get_project_sync(self.user.telegram_id, project.pk).pk, project.pk)
        self.assertIsNone(get_project_sync(self.other_user.telegram_id, project.pk))
        self.assertEqual(get_user_projects_sync(self.other_user.telegram_id), [])

    def test_project_history_pagination_is_stable_and_clamps_out_of_range_offsets(self):
        for index in range(7):
            UserProject.objects.create(
                user=self.user,
                template_key=f"history_project_{index}",
                template_version=1,
                title=f"History project {index}",
                description="Completed history entry.",
                language="Python",
                status="completed",
                project_snapshot={},
                completed_at=timezone.now(),
            )

        first = get_user_projects_page_sync(self.user.telegram_id)
        second = get_user_projects_page_sync(self.user.telegram_id, offset=5)
        clamped = get_user_projects_page_sync(self.user.telegram_id, offset=500)
        unaligned = get_user_projects_page_sync(self.user.telegram_id, offset=6)

        self.assertEqual(first["total"], 7)
        self.assertEqual(len(first["projects"]), 5)
        self.assertEqual(first["offset"], 0)
        self.assertEqual(len(second["projects"]), 2)
        self.assertEqual(second["offset"], 5)
        self.assertEqual(clamped["offset"], 5)
        self.assertEqual(unaligned["offset"], 5)
        self.assertEqual(
            [item.pk for item in clamped["projects"]],
            [item.pk for item in second["projects"]],
        )

    def test_project_history_pagination_rejects_invalid_offsets_and_page_sizes(self):
        with self.assertRaises(ValueError):
            get_user_projects_page_sync(self.user.telegram_id, offset=True)
        with self.assertRaises(ValueError):
            get_user_projects_page_sync(self.user.telegram_id, offset=-1)
        with self.assertRaises(ValueError):
            get_user_projects_page_sync(self.user.telegram_id, page_size=True)
        with self.assertRaises(ValueError):
            get_user_projects_page_sync(self.user.telegram_id, page_size=0)

    def test_missing_user_and_invalid_project_identifiers_are_handled(self):
        self.assertIsNone(start_project_sync(-1, "backend_task_api"))
        self.assertIsNone(get_project_sync(self.user.telegram_id, True))
        self.assertIsNone(get_project_sync(self.user.telegram_id, -1))
        with self.assertRaises(ValueError):
            get_user_projects_sync(self.user.telegram_id, "archived")

    def test_non_python_user_only_receives_language_neutral_project_templates(self):
        self.user.primary_language = "JavaScript"
        self.user.save(update_fields=("primary_language",))

        templates = get_available_project_templates_sync(self.user.telegram_id)

        self.assertEqual([item.key for item in templates], ["backend_task_api"])
        with self.assertRaises(ProjectTransitionError):
            start_project_sync(self.user.telegram_id, "django_rest_api")

    def test_unknown_template_is_rejected(self):
        with self.assertRaises(KeyError):
            self._start("not-a-real-template")

    def test_milestones_must_be_started_in_order(self):
        project = self._start()
        milestones = list(project.milestones.all())

        with self.assertRaises(ProjectTransitionError):
            start_project_milestone_sync(self.user.telegram_id, project.pk, milestones[1].pk)

        started = start_project_milestone_sync(self.user.telegram_id, project.pk, milestones[0].pk)
        self.assertEqual(started.status, "in_progress")
        self.assertEqual(
            start_project_milestone_sync(self.user.telegram_id, project.pk, milestones[0].pk).pk,
            milestones[0].pk,
        )

    def test_milestone_start_and_completion_are_owner_scoped(self):
        project = self._start()
        milestone = project.milestones.first()

        with self.assertRaises(ProjectNotFoundError):
            start_project_milestone_sync(self.other_user.telegram_id, project.pk, milestone.pk)

        with self.assertRaises(ProjectNotFoundError):
            start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk + 100000)

    def test_evidence_is_required_and_bounded_before_milestone_completion(self):
        project = self._start()
        milestone = project.milestones.first()
        start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)

        with self.assertRaises(ProjectTransitionError):
            complete_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk, "too short")
        with self.assertRaises(ProjectTransitionError):
            complete_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk, "x" * 1501)

        milestone.refresh_from_db()
        self.assertEqual(milestone.status, "in_progress")
        self.assertEqual(milestone.evidence, "")

    def test_repository_evidence_requires_a_supported_https_repository_url(self):
        project = self._start()
        milestone = project.milestones.first()
        start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)

        for invalid in (
            "http://github.com/acme/task-api",
            "https://github.com/acme",
            "https://example.org/acme/task-api",
            "https://user:secret@github.com/acme/task-api",
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ProjectTransitionError):
                    complete_project_milestone_sync(
                        self.user.telegram_id,
                        project.pk,
                        milestone.pk,
                        invalid,
                        "repository",
                    )

        valid = "https://github.com/acme/task-api"
        complete_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
            valid,
            "repository",
        )
        milestone.refresh_from_db()
        self.assertEqual(milestone.evidence, valid)
        self.assertEqual(milestone.evidence_type, "repository")

    def test_demo_evidence_requires_a_public_https_url(self):
        project = self._start()
        milestone = project.milestones.first()
        start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)
        with self.assertRaises(ProjectTransitionError):
            complete_project_milestone_sync(
                self.user.telegram_id,
                project.pk,
                milestone.pk,
                "http://demo.example.org/app",
                "demo",
            )
        valid = "https://task-demo.example.org/app"
        complete_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
            valid,
            "demo",
        )
        milestone.refresh_from_db()
        self.assertEqual(milestone.evidence_type, "demo")

    def test_completed_milestone_evidence_can_be_replaced_without_changing_progress(self):
        project = self._start()
        milestone = project.milestones.first()
        start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)
        complete_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
            "Defined the resources, endpoint methods, validation, and error responses.",
            "text",
        )
        milestone.refresh_from_db()
        original_completed_at = milestone.completed_at

        updated = replace_project_milestone_evidence_sync(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
            "https://github.com/acme/task-api",
            "repository",
        )

        self.assertEqual(updated.status, "completed")
        self.assertEqual(updated.evidence_type, "repository")
        self.assertEqual(updated.evidence, "https://github.com/acme/task-api")
        self.assertEqual(updated.completed_at, original_completed_at)
        project.refresh_from_db()
        self.assertEqual(project.status, "active")

    def test_evidence_replacement_is_owner_scoped_and_only_accepts_completed_milestones(self):
        project = self._start()
        milestone = project.milestones.first()
        with self.assertRaises(ProjectNotFoundError):
            replace_project_milestone_evidence_sync(
                self.other_user.telegram_id,
                project.pk,
                milestone.pk,
                "Updated evidence that belongs to a completed milestone.",
                "text",
            )
        with self.assertRaises(ProjectTransitionError):
            replace_project_milestone_evidence_sync(
                self.user.telegram_id,
                project.pk,
                milestone.pk,
                "Updated evidence that belongs to a completed milestone.",
                "text",
            )

    def test_database_rejects_evidence_for_an_uncompleted_milestone(self):
        project = self._start()
        milestone = project.milestones.first()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProjectMilestone.objects.filter(pk=milestone.pk).update(
                    evidence="Evidence cannot be stored before completion."
                )

        milestone.refresh_from_db()
        self.assertEqual(milestone.status, "pending")
        self.assertEqual(milestone.evidence, "")
        self.assertIsNone(milestone.completed_at)

    def test_database_allows_only_one_in_progress_milestone_per_project(self):
        project = self._start()
        milestones = list(project.milestones.all())
        start_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            milestones[0].pk,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProjectMilestone.objects.filter(pk=milestones[1].pk).update(
                    status="in_progress"
                )

        milestones[1].refresh_from_db()
        self.assertEqual(milestones[1].status, "pending")

    def test_service_rejects_starting_a_milestone_while_another_is_in_progress(self):
        project = self._start()
        milestones = list(project.milestones.all())
        first = milestones[0]
        third = milestones[2]
        first.status = "completed"
        first.evidence = "Completed the first milestone and verified its acceptance criteria."
        first.evidence_type = "text"
        first.completed_at = timezone.now()
        first.save(update_fields=("status", "evidence", "evidence_type", "completed_at", "updated_at"))
        third.status = "in_progress"
        third.save(update_fields=("status", "updated_at"))

        with self.assertRaises(ProjectTransitionError):
            start_project_milestone_sync(
                self.user.telegram_id,
                project.pk,
                milestones[1].pk,
            )

    def test_database_rejects_template_versions_above_positive_smallint_range(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                UserProject.objects.create(
                    user=self.user,
                    template_key="too_large_version",
                    template_version=32768,
                    title="Version out of range",
                    description="The version must fit the declared database field.",
                    language="Python",
                    project_snapshot={},
                )

    def test_database_rejects_non_positive_template_versions(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                UserProject.objects.create(
                    user=self.user,
                    template_key="invalid_version",
                    template_version=0,
                    title="Invalid version",
                    description="Invalid template version must be rejected.",
                    language="Python",
                    project_snapshot={},
                )

    def test_pending_milestone_cannot_be_completed_without_starting(self):
        project = self._start()
        milestone = project.milestones.first()

        with self.assertRaises(ProjectTransitionError):
            complete_project_milestone_sync(
                self.user.telegram_id,
                project.pk,
                milestone.pk,
                "Implemented the first milestone and verified its requirements.",
            )

        self.assertEqual(milestone.status, "pending")

    def test_completion_requires_evidence_and_unlocks_only_the_next_milestone(self):
        project = self._start()
        milestones = list(project.milestones.all())
        evidence = "Defined the resources, endpoint methods, validation, and error responses."

        start_project_milestone_sync(self.user.telegram_id, project.pk, milestones[0].pk)
        result = complete_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            milestones[0].pk,
            evidence,
        )

        self.assertEqual(result["status"], "completed")
        self.assertFalse(result["project_completed"])
        milestones[0].refresh_from_db()
        self.assertEqual(milestones[0].status, "completed")
        self.assertEqual(milestones[0].evidence, evidence)
        self.assertIsNotNone(milestones[0].completed_at)

        started_next = start_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            milestones[1].pk,
        )
        self.assertEqual(started_next.status, "in_progress")

    def test_duplicate_completion_does_not_overwrite_existing_evidence(self):
        project = self._start()
        milestone = project.milestones.first()
        start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)
        original = "Implemented and tested the first milestone with the documented acceptance criteria."
        complete_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk, original)

        result = complete_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            milestone.pk,
            "This is replacement evidence that must not overwrite the original.",
        )

        self.assertEqual(result["status"], "already_completed")
        milestone.refresh_from_db()
        self.assertEqual(milestone.evidence, original)

    def test_repeated_completion_of_final_milestone_is_idempotent(self):
        project = self._start()
        milestones = list(project.milestones.all())
        for milestone in milestones:
            start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)
            original_evidence = (
                f"Completed {milestone.title.lower()} and verified all acceptance criteria."
            )
            result = complete_project_milestone_sync(
                self.user.telegram_id,
                project.pk,
                milestone.pk,
                original_evidence,
            )

        project.refresh_from_db()
        final_milestone = milestones[-1]
        duplicate = complete_project_milestone_sync(
            self.user.telegram_id,
            project.pk,
            final_milestone.pk,
            "Replacement evidence must never overwrite the completed result.",
        )

        self.assertEqual(project.status, "completed")
        self.assertEqual(duplicate["status"], "already_completed")
        self.assertTrue(duplicate["project_completed"])
        final_milestone.refresh_from_db()
        self.assertEqual(final_milestone.evidence, original_evidence)

    def test_project_is_completed_only_after_every_milestone_has_evidence(self):
        project = self._start()
        milestones = list(project.milestones.all())
        project.refresh_from_db()
        self.assertEqual(project.status, "active")
        self.assertIsNone(project.completed_at)

        for milestone in milestones:
            start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)
            result = complete_project_milestone_sync(
                self.user.telegram_id,
                project.pk,
                milestone.pk,
                f"Completed {milestone.title.lower()} and verified the acceptance criteria.",
            )

        project.refresh_from_db()
        self.assertEqual(project.status, "completed")
        self.assertIsNotNone(project.completed_at)
        self.assertTrue(result["project_completed"])
        self.assertEqual(project.milestones.filter(status="completed").count(), len(milestones))

    def test_completed_project_cannot_restart_a_milestone_and_can_be_restarted_as_a_new_copy(self):
        project = self._start()
        for milestone in project.milestones.all():
            start_project_milestone_sync(self.user.telegram_id, project.pk, milestone.pk)
            complete_project_milestone_sync(
                self.user.telegram_id,
                project.pk,
                milestone.pk,
                f"Completed {milestone.title.lower()} and checked all acceptance criteria.",
            )

        with self.assertRaises(ProjectTransitionError):
            start_project_milestone_sync(
                self.user.telegram_id,
                project.pk,
                project.milestones.first().pk,
            )

        restarted = self._start()
        self.assertNotEqual(project.pk, restarted.pk)
        self.assertEqual(restarted.status, "active")
        self.assertEqual(restarted.milestones.filter(status="pending").count(), restarted.milestones.count())


if __name__ == "__main__":
    unittest.main()
