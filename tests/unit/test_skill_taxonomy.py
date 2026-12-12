import unittest

from bot.skill_taxonomy import SKILL_CATALOG, get_skill_definition, normalize_skill_key


class SkillTaxonomyTests(unittest.TestCase):
    def test_catalog_keys_are_stable_and_unique(self):
        self.assertEqual(len(SKILL_CATALOG), len(set(SKILL_CATALOG)))
        for key, definition in SKILL_CATALOG.items():
            self.assertEqual(key, definition.key)
            self.assertTrue(key.replace("_", "").isalnum())

    def test_known_aliases_normalize_to_canonical_keys(self):
        self.assertEqual(normalize_skill_key("Unit Testing"), "testing")
        self.assertEqual(normalize_skill_key("مدیریت خطا"), "error_handling")
        self.assertEqual(normalize_skill_key("REST API"), "api_design")

    def test_unknown_or_non_text_skills_are_rejected(self):
        self.assertIsNone(normalize_skill_key("invented skill"))
        self.assertIsNone(normalize_skill_key(None))
        self.assertIsNone(normalize_skill_key(42))

    def test_definition_lookup_is_safe(self):
        self.assertEqual(get_skill_definition("testing").name, "Automated testing")
        self.assertIsNone(get_skill_definition("unknown"))


if __name__ == "__main__":
    unittest.main()
