import unittest
from tests import support
from bot.skill_assessment_bank import QUESTIONS, public_question


class SkillAssessmentBankTests(unittest.TestCase):
    def test_questions_have_valid_catalog_skills_and_four_distinct_options(self):
        from bot.skill_taxonomy import SKILL_CATALOG
        for question in QUESTIONS:
            self.assertIn(question["skill"], SKILL_CATALOG)
            self.assertEqual(set(question["options"]), {"a", "b", "c", "d"})
            self.assertIn(question["correct"], question["options"])
            self.assertTrue(question["prompt"])
            self.assertTrue(question["explanation"])

    def test_public_payload_does_not_expose_correct_answer(self):
        question = public_question(0)
        self.assertNotIn("correct", question)
        self.assertNotIn("explanation", question)
        with self.assertRaises(IndexError):
            public_question(99)


if __name__ == "__main__":
    unittest.main()
