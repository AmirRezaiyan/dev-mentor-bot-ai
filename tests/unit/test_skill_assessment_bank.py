import unittest

from tests import support
from bot.skill_assessment_bank import (
    DIFFICULTY_ORDER,
    QUESTIONS,
    QUESTIONS_BY_ID,
    QUESTIONS_BY_SKILL,
    QUESTION_BANK,
    SKILL_KEYS,
    public_question,
)
from bot.skill_taxonomy import SKILL_CATALOG


class SkillAssessmentBankTests(unittest.TestCase):
    def test_each_supported_skill_has_one_valid_question_at_every_difficulty(self):
        self.assertEqual(len(QUESTION_BANK), len(SKILL_KEYS) * len(DIFFICULTY_ORDER))
        self.assertEqual(len(QUESTIONS_BY_ID), len(QUESTION_BANK))
        for skill in SKILL_KEYS:
            self.assertIn(skill, SKILL_CATALOG)
            self.assertEqual(set(QUESTIONS_BY_SKILL[skill]), set(DIFFICULTY_ORDER))
            for difficulty in DIFFICULTY_ORDER:
                question = QUESTIONS_BY_ID[QUESTIONS_BY_SKILL[skill][difficulty]]
                self.assertEqual(question["skill"], skill)
                self.assertEqual(question["difficulty"], difficulty)
                self.assertEqual(set(question["options"]), {"a", "b", "c", "d"})
                self.assertIn(question["correct"], question["options"])
                self.assertTrue(question["prompt"])
                self.assertTrue(question["explanation"])

    def test_phase_one_medium_questions_remain_compatible(self):
        self.assertEqual(len(QUESTIONS), len(SKILL_KEYS))
        self.assertTrue(all(question["difficulty"] == "medium" for question in QUESTIONS))
        self.assertEqual([question["skill"] for question in QUESTIONS], list(SKILL_KEYS))

    def test_public_payload_never_exposes_answers_or_explanations(self):
        question = public_question(0)
        self.assertNotIn("correct", question)
        self.assertNotIn("explanation", question)
        self.assertIn("difficulty", question)
        with self.assertRaises(IndexError):
            public_question(99)


if __name__ == "__main__":
    unittest.main()
