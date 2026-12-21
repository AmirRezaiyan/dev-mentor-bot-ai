import unittest
from datetime import timedelta
from uuid import uuid4

from asgiref.sync import sync_to_async
from django.utils import timezone

from tests import support
from bot.models import BotUser, SubmissionClaim
from bot.states import ChallengeSubmission, Onboarding
from bot.utils.submission_state import clear_active_submission_state


class FakeState:
    def __init__(self, current=None, data=None):
        self.current = current
        self.data = dict(data or {})
        self.cleared = False

    async def get_state(self):
        return self.current

    async def get_data(self):
        return dict(self.data)

    async def clear(self):
        self.current = None
        self.data.clear()
        self.cleared = True


class SubmissionStateCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def _create_user(self):
        telegram_id = 8_000_000_000 + uuid4().int % 1_000_000_000
        return await sync_to_async(BotUser.objects.create)(telegram_id=telegram_id)

    async def test_releases_claim_using_original_submission_date(self):
        user = await self._create_user()
        submission_date = timezone.localdate() - timedelta(days=1)
        token = uuid4()
        claim = await sync_to_async(SubmissionClaim.objects.create)(
            user=user,
            date=submission_date,
            claim_token=token,
        )
        state = FakeState(
            ChallengeSubmission.awaiting_submission.state,
            {"claim_token": str(token), "submission_date": submission_date.isoformat()},
        )

        result = await clear_active_submission_state(state, user.telegram_id)

        exists = await sync_to_async(SubmissionClaim.objects.filter(pk=claim.pk).exists)()
        self.assertTrue(result)
        self.assertFalse(exists)
        self.assertTrue(state.cleared)


    async def test_legacy_fsm_without_submission_date_releases_previous_day_claim(self):
        user = await self._create_user()
        token = uuid4()
        previous_day = timezone.localdate() - timedelta(days=1)
        claim = await sync_to_async(SubmissionClaim.objects.create)(
            user=user,
            date=previous_day,
            claim_token=token,
        )
        state = FakeState(
            ChallengeSubmission.awaiting_submission.state,
            {"claim_token": str(token), "challenge_key": "legacy-key"},
        )

        result = await clear_active_submission_state(state, user.telegram_id)

        exists = await sync_to_async(SubmissionClaim.objects.filter(pk=claim.pk).exists)()
        self.assertTrue(result)
        self.assertFalse(exists)
        self.assertTrue(state.cleared)

    async def test_preserves_submission_state_when_claim_release_cannot_be_validated(self):
        state = FakeState(
            ChallengeSubmission.awaiting_submission.state,
            {"claim_token": str(uuid4()), "submission_date": "invalid-date"},
        )

        result = await clear_active_submission_state(state, 123)

        self.assertFalse(result)
        self.assertFalse(state.cleared)
        self.assertEqual(state.current, ChallengeSubmission.awaiting_submission.state)

    async def test_unrelated_fsm_state_is_not_changed(self):
        state = FakeState(Onboarding.language.state, {"language_candidate": "Python"})

        result = await clear_active_submission_state(state, 123)

        self.assertIsNone(result)
        self.assertFalse(state.cleared)
        self.assertEqual(state.current, Onboarding.language.state)
        self.assertEqual(state.data["language_candidate"], "Python")

    async def test_missing_state_is_safe(self):
        self.assertIsNone(await clear_active_submission_state(None, 123))

    async def test_old_cleanup_does_not_clear_new_state_created_while_claim_is_released(self):
        from unittest.mock import patch
        from bot.utils import submission_state as cleanup

        user = await self._create_user()
        submission_date = timezone.localdate()
        token = uuid4()
        await sync_to_async(SubmissionClaim.objects.create)(
            user=user,
            date=submission_date,
            claim_token=token,
        )
        state = FakeState(
            ChallengeSubmission.awaiting_submission.state,
            {
                "claim_token": str(token),
                "submission_date": submission_date.isoformat(),
                "submission_session_id": "old-session",
                "challenge_key": "old-challenge",
            },
        )

        from asgiref.sync import sync_to_async as real_sync_to_async

        def release_then_replace_state(function, **kwargs):
            async def run(*args, **inner_kwargs):
                result = await real_sync_to_async(
                    function,
                    thread_sensitive=False,
                )(*args, **inner_kwargs)
                state.current = ChallengeSubmission.awaiting_submission.state
                state.data = {
                    "submission_session_id": "new-session",
                    "challenge_key": "new-challenge",
                }
                return result
            return run

        with patch.object(cleanup, "sync_to_async", side_effect=release_then_replace_state):
            result = await cleanup.clear_active_submission_state(state, user.telegram_id)

        remaining_claims = await sync_to_async(SubmissionClaim.objects.filter(user=user).count)()
        self.assertTrue(result)
        self.assertEqual(remaining_claims, 0)
        self.assertFalse(state.cleared)
        self.assertEqual(state.data["submission_session_id"], "new-session")
        self.assertEqual(state.data["challenge_key"], "new-challenge")



class SubmissionSessionIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_old_submission_handler_cannot_clear_a_new_session(self):
        from bot.utils.submission_state import clear_submission_state_if_current

        state = FakeState(
            ChallengeSubmission.awaiting_submission.state,
            {"submission_session_id": "new-session"},
        )

        cleared = await clear_submission_state_if_current(state, "old-session")

        self.assertFalse(cleared)
        self.assertFalse(state.cleared)
        self.assertEqual(state.data["submission_session_id"], "new-session")

    async def test_current_submission_handler_can_clear_its_own_session(self):
        from bot.utils.submission_state import clear_submission_state_if_current

        state = FakeState(
            ChallengeSubmission.awaiting_submission.state,
            {"submission_session_id": "current-session"},
        )

        cleared = await clear_submission_state_if_current(state, "current-session")

        self.assertTrue(cleared)
        self.assertTrue(state.cleared)


if __name__ == "__main__":
    unittest.main()
