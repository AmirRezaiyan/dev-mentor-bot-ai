import unittest

from bot.ui.messages import MAX_MESSAGE_LENGTH, format_learning_analytics


class LearningAnalyticsMessageTests(unittest.TestCase):
    def _report(self):
        return {
            "activity": {"active_days_7": 4, "active_days_30": 12},
            "challenges": {
                "completed_7": 3,
                "completed_30": 8,
                "completed_previous_7": 1,
                "change_7": 2,
                "lifetime_completed": 14,
            },
            "submissions": {
                "attempts_7": 5,
                "attempts_30": 9,
                "accepted_30": 6,
                "rejected_30": 3,
                "acceptance_rate_30": 66.7,
            },
            "skills": {
                "evaluated": 2,
                "average_mastery_percent": 72.5,
                "improving": 1,
                "declining": 1,
                "needs_practice": 1,
                "strongest": {"name": "<Python>", "mastery_percent": 90.0},
                "priority": {"name": "<Django & ORM>", "weakness_percent": 60.0, "trend": "declining"},
                "assessments_30": 4,
                "reviews_due": 1,
                "next_review_at": None,
            },
            "roadmap": {
                "active": True,
                "title": "<Backend path>",
                "total_nodes": 4,
                "completed_nodes": 2,
                "in_progress_nodes": 1,
                "completion_percent": 50,
            },
            "projects": {
                "active_count": 1,
                "milestones_total": 5,
                "milestones_completed": 2,
                "completion_percent": 40,
            },
        }

    def test_dashboard_formats_persian_metrics_and_escapes_dynamic_content(self):
        rendered = format_learning_analytics(self._report())
        self.assertIn("روزهای فعال: ۴ از ۷ روز اخیر و ۱۲ از ۳۰ روز اخیر", rendered)
        self.assertIn("۳ در ۷ روز اخیر و ۸ در ۳۰ روز اخیر", rendered)
        self.assertIn("۶۶.۷٪", rendered)
        self.assertIn("&lt;Python&gt;", rendered)
        self.assertIn("&lt;Django &amp; ORM&gt;", rendered)
        self.assertIn("&lt;Backend path&gt;", rendered)
        self.assertIn("/review_skills", rendered)
        self.assertLess(len(rendered), MAX_MESSAGE_LENGTH)
        self.assertNotIn("<Python>", rendered)

    def test_empty_report_does_not_invent_zero_percent_mastery_or_submission_rate(self):
        empty = {
            "activity": {"active_days_7": 0, "active_days_30": 0},
            "challenges": {
                "completed_7": 0,
                "completed_30": 0,
                "completed_previous_7": 0,
                "change_7": 0,
                "lifetime_completed": 0,
            },
            "submissions": {
                "attempts_7": 0,
                "attempts_30": 0,
                "accepted_30": 0,
                "rejected_30": 0,
                "acceptance_rate_30": None,
            },
            "skills": {
                "evaluated": 0,
                "average_mastery_percent": None,
                "improving": 0,
                "declining": 0,
                "needs_practice": 0,
                "strongest": None,
                "priority": None,
                "reviews_due": 0,
                "next_review_at": None,
            },
            "roadmap": {"active": False},
            "projects": {"active_count": 0},
        }
        rendered = format_learning_analytics(empty)
        self.assertIn("هنوز شواهد کافی", rendered)
        self.assertIn("ارسال بررسی‌شده‌ای", rendered)
        self.assertNotIn("برآورد میانگین تسلط: ۰٪", rendered)
        self.assertLess(len(rendered), MAX_MESSAGE_LENGTH)

    def test_missing_profile_has_clear_next_step(self):
        self.assertIn("/start", format_learning_analytics(None))


if __name__ == "__main__":
    unittest.main()
