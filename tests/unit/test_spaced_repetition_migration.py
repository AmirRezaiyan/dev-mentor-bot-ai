import importlib
import unittest
from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone


migration = importlib.import_module("bot.migrations.0025_spaced_repetition")


class FakeProgressRow:
    def __init__(self, *, weakness_score, last_assessed_at, mastery_score, assessment_count):
        self.weakness_score = weakness_score
        self.last_assessed_at = last_assessed_at
        self.mastery_score = mastery_score
        self.assessment_count = assessment_count
        self.review_interval_days = 0
        self.review_repetitions = 0
        self.review_ease_factor = 2.5
        self.next_review_at = None
        self.saved_fields = None

    def save(self, update_fields=None):
        self.saved_fields = update_fields


class FakeRows(list):
    def iterator(self):
        return iter(self)


class FakeManager:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return FakeRows(self.rows)


class FakeApps:
    def __init__(self, rows):
        self.rows = rows

    def get_model(self, app_label, model_name):
        if (app_label, model_name) != ("bot", "UserSkillProgress"):
            raise AssertionError("Unexpected migration model lookup")
        return type("HistoricalProgress", (), {"objects": FakeManager(self.rows)})


class SpacedRepetitionMigrationTests(unittest.TestCase):
    def test_existing_progress_gets_due_dates_without_changing_learning_history(self):
        now = timezone.now()
        rows = [
            FakeProgressRow(
                weakness_score=0.8,
                last_assessed_at=now - timedelta(days=4),
                mastery_score=0.2,
                assessment_count=5,
            ),
            FakeProgressRow(
                weakness_score=0.4,
                last_assessed_at=now - timedelta(days=5),
                mastery_score=0.6,
                assessment_count=3,
            ),
            FakeProgressRow(
                weakness_score=0.1,
                last_assessed_at=None,
                mastery_score=0.9,
                assessment_count=1,
            ),
        ]
        original_history = [(item.mastery_score, item.assessment_count, item.last_assessed_at) for item in rows]

        with patch.object(migration.timezone, "now", return_value=now):
            migration.initialize_review_schedule(FakeApps(rows), schema_editor=None)

        self.assertEqual([item.review_interval_days for item in rows], [1, 3, 6])
        self.assertEqual([item.review_repetitions for item in rows], [0, 0, 0])
        self.assertEqual([item.review_ease_factor for item in rows], [2.5, 2.5, 2.5])
        self.assertEqual(rows[0].next_review_at, now - timedelta(days=3))
        self.assertEqual(rows[1].next_review_at, now - timedelta(days=2))
        self.assertEqual(rows[2].next_review_at, now + timedelta(days=6))
        self.assertEqual(
            [(item.mastery_score, item.assessment_count, item.last_assessed_at) for item in rows],
            original_history,
        )
        expected_fields = {"review_interval_days", "review_repetitions", "review_ease_factor", "next_review_at"}
        self.assertTrue(all(set(item.saved_fields) == expected_fields for item in rows))


if __name__ == "__main__":
    unittest.main()
