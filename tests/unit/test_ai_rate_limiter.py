import unittest
from datetime import datetime, timezone

from tests import support
from bot.models import AIRequestBucket
from bot.services.ai_rate_limit_service import consume_ai_request_sync


class AIRequestLimiterTests(unittest.TestCase):
    def test_limit_is_shared_by_the_same_telegram_user_within_one_minute(self):
        telegram_id = 810001
        now = datetime(2026, 12, 13, 12, 30, 17, tzinfo=timezone.utc)

        self.assertTrue(consume_ai_request_sync(telegram_id, now=now, limit=2))
        self.assertTrue(consume_ai_request_sync(telegram_id, now=now, limit=2))
        self.assertFalse(consume_ai_request_sync(telegram_id, now=now, limit=2))
        bucket = AIRequestBucket.objects.get(telegram_id=telegram_id, window_start=now.replace(second=0, microsecond=0))
        self.assertEqual(bucket.request_count, 2)

    def test_limit_resets_at_the_next_fixed_minute_window(self):
        telegram_id = 810002
        first_window = datetime(2026, 12, 13, 12, 30, 59, tzinfo=timezone.utc)
        next_window = datetime(2026, 12, 13, 12, 31, 0, tzinfo=timezone.utc)

        self.assertTrue(consume_ai_request_sync(telegram_id, now=first_window, limit=1))
        self.assertFalse(consume_ai_request_sync(telegram_id, now=first_window, limit=1))
        self.assertTrue(consume_ai_request_sync(telegram_id, now=next_window, limit=1))
        self.assertEqual(AIRequestBucket.objects.filter(telegram_id=telegram_id).count(), 2)

    def test_users_have_independent_buckets(self):
        now = datetime(2026, 12, 13, 12, 30, 17, tzinfo=timezone.utc)
        self.assertTrue(consume_ai_request_sync(810003, now=now, limit=1))
        self.assertFalse(consume_ai_request_sync(810003, now=now, limit=1))
        self.assertTrue(consume_ai_request_sync(810004, now=now, limit=1))

    def test_pruning_is_scoped_to_the_requesting_user(self):
        now = datetime(2026, 12, 13, 12, 30, 17, tzinfo=timezone.utc)
        old_window = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)
        AIRequestBucket.objects.create(
            telegram_id=810006,
            window_start=old_window,
            request_count=2,
        )
        AIRequestBucket.objects.create(
            telegram_id=810007,
            window_start=old_window,
            request_count=2,
        )

        self.assertTrue(consume_ai_request_sync(810006, now=now, limit=3))

        self.assertFalse(AIRequestBucket.objects.filter(
            telegram_id=810006,
            window_start=old_window,
        ).exists())
        self.assertTrue(AIRequestBucket.objects.filter(
            telegram_id=810007,
            window_start=old_window,
        ).exists())

    def test_old_buckets_are_pruned(self):
        telegram_id = 810005
        now = datetime(2026, 12, 13, 12, 30, 17, tzinfo=timezone.utc)
        AIRequestBucket.objects.create(
            telegram_id=telegram_id,
            window_start=datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc),
            request_count=2,
        )

        self.assertTrue(consume_ai_request_sync(telegram_id, now=now, limit=3))
        self.assertEqual(AIRequestBucket.objects.filter(telegram_id=telegram_id).count(), 1)


if __name__ == "__main__":
    unittest.main()
