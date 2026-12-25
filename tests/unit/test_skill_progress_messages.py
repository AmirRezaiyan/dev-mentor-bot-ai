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
        self.assertIn("۷۲٪", message)
        self.assertIn("۲۸٪", message)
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

    def test_progress_distinguishes_unsupported_skills_from_unscheduled_supported_skills(self):
        item = SimpleNamespace(
            skill=SimpleNamespace(name="Frontend", key="frontend"),
            mastery_score=0.6,
            weakness_score=0.4,
            trend="stable",
            assessment_count=1,
            next_review_at=None,
        )
        message = format_skill_progress([item])
        self.assertIn("مرور فاصله‌دار: فعلاً برای این مهارت در دسترس نیست", message)
        self.assertNotIn("هنوز تنظیم نشده", message)

    def test_future_review_is_shown_as_relative_days_not_utc_date(self):
        from datetime import timedelta
        item = SimpleNamespace(
            skill=SimpleNamespace(name="Testing", key="testing"),
            mastery_score=0.6,
            weakness_score=0.4,
            trend="stable",
            assessment_count=1,
            next_review_at=timezone.now() + timedelta(days=2),
        )
        message = format_skill_progress([item])
        self.assertIn("مرور بعدی: حدود ۲ روز دیگر", message)


if __name__ == "__main__":
    unittest.main()
