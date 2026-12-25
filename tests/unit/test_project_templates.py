import unittest
from dataclasses import replace

from tests import support
from bot.roadmap_templates import SKILLS
from bot.project_templates import (
    TEMPLATES,
    ProjectTemplateValidationError,
    get_template,
    get_templates_for_language,
    validate_all_templates,
    validate_template,
)


class ProjectTemplateTests(unittest.TestCase):
    def test_all_curated_templates_pass_validation(self):
        validate_all_templates()
        self.assertGreaterEqual(len(TEMPLATES), 3)
        self.assertEqual({template.version for template in TEMPLATES.values()}, {2})
        for template in TEMPLATES.values():
            self.assertGreaterEqual(len(template.milestones), 2)
            self.assertEqual(len({item.key for item in template.milestones}), len(template.milestones))
            for milestone in template.milestones:
                self.assertTrue(set(milestone.skill_keys).issubset(SKILLS))
                self.assertTrue(milestone.evidence_guidance.strip())
                self.assertLessEqual(len(milestone.evidence_guidance), 500)

    def test_language_neutral_project_does_not_claim_framework_specific_skills(self):
        template = get_template("backend_task_api")
        referenced_skills = {
            key
            for milestone in template.milestones
            for key in milestone.skill_keys
        }
        self.assertIn("authentication", referenced_skills)
        self.assertNotIn("django", referenced_skills)
        self.assertTrue(referenced_skills.issubset(SKILLS))

    def test_template_version_respects_positive_small_integer_storage_range(self):
        template = get_template("backend_task_api")
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, version=32768))

    def test_template_lookup_and_language_filtering(self):
        self.assertEqual(get_template("backend_task_api").key, "backend_task_api")
        self.assertEqual(
            {item.key for item in get_templates_for_language("Python")},
            set(TEMPLATES),
        )
        self.assertEqual(
            {item.key for item in get_templates_for_language("JavaScript")},
            {"backend_task_api"},
        )
        self.assertEqual(
            {item.key for item in get_templates_for_language(None)},
            {"backend_task_api"},
        )
        with self.assertRaises(KeyError):
            get_template("not-a-project")

    def test_invalid_key_version_levels_and_milestone_keys_are_rejected(self):
        template = get_template("backend_task_api")
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, key="Bad Key"))
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, version=True))
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, recommended_levels=("expert",)))
        duplicated = replace(
            template,
            milestones=(template.milestones[0], replace(template.milestones[1], key=template.milestones[0].key), *template.milestones[2:]),
        )
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(duplicated)

    def test_template_keys_fit_telegram_callback_byte_limits(self):
        template = get_template("backend_task_api")
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, key="a" + "b" * 51))

    def test_malformed_language_and_unhashable_levels_raise_validation_errors(self):
        template = get_template("backend_task_api")
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, language=[]))
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, recommended_levels=([],)))

    def test_invalid_skill_reference_and_empty_acceptance_criteria_are_rejected(self):
        template = get_template("backend_task_api")
        invalid_skill = replace(template.milestones[0], skill_keys=("unknown_skill",))
        invalid_criteria = replace(template.milestones[0], acceptance_criteria=())
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, milestones=(invalid_skill, *template.milestones[1:])))
        with self.assertRaises(ProjectTemplateValidationError):
            validate_template(replace(template, milestones=(invalid_criteria, *template.milestones[1:])))


if __name__ == "__main__":
    unittest.main()
