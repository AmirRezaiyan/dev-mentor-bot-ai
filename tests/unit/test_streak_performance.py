import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.utils import timezone

from tests import support
from bot.models import BotUser, ChallengeAttempt
from bot.services.challenge_service import _compute_streak_sync


class ChallengeStreakQueryTests(unittest.TestCase):
    def setUp(self):
        self.user = BotUser.objects.create(
            telegram_id=920000000 + uuid4().int % 100000000,
        )
        self.today = timezone.localdate()
        for offset in (0, 1, 2, 3, 4, 6, 7):
            ChallengeAttempt.objects.create(
                user=self.user,
                date=self.today - timedelta(days=offset),
                challenge_key=f"challenge-{offset}",
            )

    def test_service_calculates_streak_with_one_query_and_stops_at_first_gap(self):
        manager = ChallengeAttempt.objects
        original_filter = manager.filter

        with patch.object(manager, "filter", wraps=original_filter) as filter_mock:
            streak = _compute_streak_sync(self.user, self.today)

        self.assertEqual(streak, 5)
        self.assertEqual(filter_mock.call_count, 1)

    def test_model_streak_method_calculates_with_one_query(self):
        attempt = ChallengeAttempt.objects.get(user=self.user, date=self.today)
        manager = ChallengeAttempt.objects
        original_filter = manager.filter

        with patch.object(manager, "filter", wraps=original_filter) as filter_mock:
            streak = attempt.streak_count()

        self.assertEqual(streak, 5)
        self.assertEqual(filter_mock.call_count, 1)

    def test_service_returns_zero_when_today_has_no_attempt(self):
        other_user = BotUser.objects.create(
            telegram_id=920000000 + uuid4().int % 100000000,
        )
        ChallengeAttempt.objects.create(
            user=other_user,
            date=self.today - timedelta(days=1),
            challenge_key="yesterday",
        )

        self.assertEqual(_compute_streak_sync(other_user, self.today), 0)


if __name__ == "__main__":
    unittest.main()
