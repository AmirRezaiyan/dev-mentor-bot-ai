from datetime import timedelta
from types import SimpleNamespace
import unittest
from django.utils import timezone

from bot.ui.messages import format_skill_progress


class SkillProgressMessageTests(unittest.TestCase):
    def test_empty_progress_explains_when_data_will_appear(self):
        message = format_skill_progress([])
        self.assertIn("هنوز ارزیابی مهارتی ثبت نشده", message)
        self.assertIn("\n", message)
        self.assertNotIn("\\n", message)

    def test_progress_displays_mastery_weakness_and_trend(self):
        item = SimpleNamespace(
            skill=SimpleNamespace(name="Testing"),
            mastery_score=0.72,
            weakness_score=0.28,
            trend="improving",
            assessment_count=4,
        )
        message = format_skill_progress([item])
        self.assertIn("Testing", message)
        self.assertIn("72%", message)
        self.assertIn("28%", message)
        self.assertIn("در حال بهبود", message)
        self.assertIn("\n", message)
        self.assertNotIn("\\n", message)

    def test_progress_includes_spaced_review_status(self):
        item = SimpleNamespace(
            skill=SimpleNamespace(name="Testing"), mastery_score=0.6, weakness_score=0.4,
            trend="stable", assessment_count=2, next_review_at=timezone.now() - timedelta(minutes=1),
        )
        message = format_skill_progress([item])
        self.assertIn("مرور: سررسید شده", message)


if __name__ == "__main__":
    unittest.main()
