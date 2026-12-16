import unittest

from bot.services.code_review_service import _normalize_skill_gaps


class SkillGapValidationTests(unittest.TestCase):
    def test_only_known_canonical_skills_and_valid_confidence_are_kept(self):
        gaps = _normalize_skill_gaps([
            {"skill": "Unit Testing", "severity": "high", "confidence": 0.9, "evidence": "No tests"},
            {"skill": "made_up", "severity": "high", "confidence": 0.99, "evidence": "x"},
            {"skill": "testing", "severity": "urgent", "confidence": 0.9, "evidence": "x"},
            {"skill": "error_handling", "severity": "medium", "confidence": "0.9", "evidence": "x"},
        ])
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["skill"], "testing")

    def test_malformed_severity_and_extreme_confidence_are_ignored_safely(self):
        gaps = _normalize_skill_gaps([
            {"skill": "testing", "severity": [], "confidence": 0.9, "evidence": "Bad severity"},
            {"skill": "security", "severity": "high", "confidence": 10**10000, "evidence": "Huge integer"},
            {"skill": "performance", "severity": "high", "confidence": float("nan"), "evidence": "Not finite"},
            {"skill": "clean_code", "severity": "medium", "confidence": 0.9, "evidence": "   "},
        ])
        self.assertEqual(gaps, [])

    def test_duplicate_skills_and_low_confidence_are_ignored(self):
        gaps = _normalize_skill_gaps([
            {"skill": "testing", "severity": "high", "confidence": 0.9, "evidence": "No tests"},
            {"skill": "testing", "severity": "medium", "confidence": 0.8, "evidence": "Duplicate"},
            {"skill": "security", "severity": "low", "confidence": 0.2, "evidence": "Guess"},
        ])
        self.assertEqual(len(gaps), 1)


if __name__ == "__main__":
    unittest.main()
