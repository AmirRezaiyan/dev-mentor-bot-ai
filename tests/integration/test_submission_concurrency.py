import asyncio
import threading
import unittest
import uuid
from django.db import IntegrityError, connections, transaction
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from asgiref.sync import sync_to_async
from django.utils import timezone
from datetime import datetime, time, timedelta

from tests import support
from bot.adaptive_difficulty import apply_challenge_evaluation, get_recent_evaluation_scores
from bot.handlers import submission
from bot.models import (
    BotUser,
    ChallengeAttempt,
    DailyChallenge,
    LearningRoadmap,
    LearningSkill,
    ProcessedSubmissionEvent,
    RoadmapNode,
    SubmissionClaim,
)
from bot.services import challenge_service
from bot.services.challenge_service import acquire_submission_claim, release_submission_claim


def run_and_close_thread_connections(function, *args):
    try:
        return function(*args)
    finally:
        connections.close_all()


class FakeState:
    def __init__(self):
        self.cleared = False
        self.current = submission.ChallengeSubmission.awaiting_submission.state
        self.data = {"challenge_key": "race-key"}

    async def get_state(self):
        return self.current

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def clear(self):
        self.current = None
        self.data.clear()
        self.cleared = True


class FakeMessage:
    def __init__(self, user_id, message_id=1):
        self.from_user = SimpleNamespace(id=user_id)
        self.chat = SimpleNamespace(id=user_id)
        self.message_id = message_id
        self.text = "def solve():\n    return 42"
        self.document = None
        self.answers = []

    async def answer(self, text, **kwargs):
        self.answers.append(text)


class SubmissionConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncTearDown(self):
        await sync_to_async(connections.close_all)()

    @staticmethod
    def _sync_to_async_closing_connection(function, **options):
        async def run(*args, **kwargs):
            def invoke_and_close():
                try:
                    return function(*args, **kwargs)
                finally:
                    connections.close_all()

            return await sync_to_async(invoke_and_close, **options)()
        return run

    async def _create_user_and_challenge(self, challenge_key):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user,
            date=today,
            challenge_key=challenge_key,
            title="Concurrency test",
            description="Return a fixed result",
        )
        await sync_to_async(connections.close_all)()
        return user, today

    async def _seed_evaluated_challenges(self, user, scores):
        today = timezone.localdate()
        for offset, score in enumerate(scores, start=1):
            await sync_to_async(DailyChallenge.objects.create)(
                user=user,
                date=today - timedelta(days=offset),
                challenge_key=f"history-{offset}",
                title="Historical challenge",
                adaptive_score=score,
                adaptive_evaluated_at=timezone.now() - timedelta(days=offset),
            )

    async def _create_evaluation(self, user, challenge_date, evaluated_at, score, difficulty="medium"):
        return await sync_to_async(DailyChallenge.objects.create)(
            user=user,
            date=challenge_date,
            challenge_key=f"evaluation-{uuid.uuid4().hex}",
            title="Recorded evaluation",
            difficulty=difficulty,
            adaptive_score=score,
            adaptive_evaluated_at=evaluated_at,
        )

    async def _apply_evaluation(self, user, challenge, *, solved, submissions, now=None):
        def apply():
            with transaction.atomic():
                locked_challenge = DailyChallenge.objects.select_for_update().get(pk=challenge.pk)
                return apply_challenge_evaluation(
                    user.id,
                    locked_challenge,
                    solved=solved,
                    evaluated_submissions=submissions,
                    now=now,
                )

        return await sync_to_async(apply)()

    async def test_parallel_submissions_only_run_verifier_once(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user,
            date=today,
            challenge_key="race-key",
            title="Concurrency test",
            description="Return a fixed result",
        )
        roadmap = await sync_to_async(LearningRoadmap.objects.create)(
            user=user,
            target_role="Concurrency test",
            template_key="python_general",
            template_version=1,
        )
        skill = await sync_to_async(LearningSkill.objects.create)(
            key=f"race_skill_{uuid.uuid4().hex[:12]}",
            name="Concurrency skill",
            category="testing",
        )
        roadmap_node = await sync_to_async(RoadmapNode.objects.create)(
            roadmap=roadmap,
            skill=skill,
            node_key="race_stage",
            title="Concurrency stage",
            position=0,
            status="available",
        )
        await sync_to_async(DailyChallenge.objects.filter(user=user, date=today).update)(roadmap_node=roadmap_node)
        await sync_to_async(connections.close_all)()
        verifier_started = asyncio.Event()
        release_verifier = asyncio.Event()

        async def slow_verifier(*args):
            verifier_started.set()
            await release_verifier.wait()
            return {"ok": True, "score": 1.0, "reason": "complete"}

        feedback = SimpleNamespace(score=0.8, strengths="clear", weaknesses="", suggestions="test")
        with patch.object(submission, "sync_to_async", self._sync_to_async_closing_connection), patch.object(submission, "verify_submission", new=AsyncMock(side_effect=slow_verifier)) as verifier, patch.object(submission, "review_code_structured", new=AsyncMock(return_value=(feedback, False))):
            first = asyncio.create_task(submission.handle_submission(FakeMessage(user_id), FakeState()))
            await asyncio.wait_for(verifier_started.wait(), timeout=2)
            second = asyncio.create_task(submission.handle_submission(FakeMessage(user_id), FakeState()))
            await asyncio.sleep(0.05)
            release_verifier.set()
            await asyncio.gather(first, second)

        attempt_count = await sync_to_async(ChallengeAttempt.objects.filter(user=user, date=today).count)()
        self.assertEqual(verifier.await_count, 1)
        self.assertEqual(attempt_count, 1)
        completed_node = await sync_to_async(RoadmapNode.objects.get)(pk=roadmap_node.pk)
        self.assertEqual(completed_node.status, "completed")

    async def test_repeated_delivery_of_rejected_message_is_counted_once(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user, date=today, challenge_key="replay-failure", title="Replay test"
        )
        verifier = AsyncMock(return_value={"ok": False, "score": 0.1, "reason": "incomplete"})

        with patch.object(submission, "verify_submission", new=verifier):
            await submission.handle_submission(FakeMessage(user_id, message_id=51), FakeState())
            await submission.handle_submission(FakeMessage(user_id, message_id=51), FakeState())

        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)
        event_count = await sync_to_async(
            ProcessedSubmissionEvent.objects.filter(chat_id=user_id, message_id=51).count
        )()
        self.assertEqual(verifier.await_count, 1)
        self.assertEqual(challenge.failed_submission_count, 1)
        self.assertEqual(event_count, 1)

    async def test_distinct_rejected_messages_count_as_distinct_attempts(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user, date=today, challenge_key="distinct-failures", title="Distinct test"
        )
        verifier = AsyncMock(return_value={"ok": False, "score": 0.1, "reason": "incomplete"})

        with patch.object(submission, "verify_submission", new=verifier):
            for message_id in (61, 62):
                await submission.handle_submission(FakeMessage(user_id, message_id), FakeState())

        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)
        event_count = await sync_to_async(ProcessedSubmissionEvent.objects.filter(challenge=challenge).count)()
        self.assertEqual(verifier.await_count, 2)
        self.assertEqual(challenge.failed_submission_count, 2)
        self.assertEqual(event_count, 2)

    async def test_concurrent_delivery_of_same_rejected_message_counts_once(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user, date=today, challenge_key="concurrent-replay", title="Concurrent replay"
        )
        verifier_started = asyncio.Event()
        finish_verifier = asyncio.Event()

        async def slow_rejection(*args):
            verifier_started.set()
            await finish_verifier.wait()
            return {"ok": False, "score": 0.1, "reason": "incomplete"}

        verifier = AsyncMock(side_effect=slow_rejection)
        with patch.object(submission, "verify_submission", new=verifier):
            first = asyncio.create_task(submission.handle_submission(FakeMessage(user_id, 71), FakeState()))
            await asyncio.wait_for(verifier_started.wait(), timeout=2)
            second = asyncio.create_task(submission.handle_submission(FakeMessage(user_id, 71), FakeState()))
            await asyncio.sleep(0.05)
            finish_verifier.set()
            await asyncio.gather(first, second)

        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)
        self.assertEqual(verifier.await_count, 1)
        self.assertEqual(challenge.failed_submission_count, 1)

    async def test_unique_receipt_serializes_duplicate_event_across_distinct_claims(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)
        await sync_to_async(DailyChallenge.objects.create)(
            user=user, date=today, challenge_key="same-event-today", title="Today"
        )
        await sync_to_async(DailyChallenge.objects.create)(
            user=user, date=tomorrow, challenge_key="same-event-tomorrow", title="Tomorrow"
        )
        claims = [
            (today, "same-event-today", await sync_to_async(acquire_submission_claim)(user, today)),
            (tomorrow, "same-event-tomorrow", await sync_to_async(acquire_submission_claim)(user, tomorrow)),
        ]
        barrier = threading.Barrier(2)

        def record_same_event(claim_date, challenge_key, token):
            barrier.wait(timeout=3)
            return run_and_close_thread_connections(
                challenge_service.record_failed_submission,
                user.id,
                claim_date,
                token,
                challenge_key,
                user.telegram_id,
                101,
            )

        results = await asyncio.gather(
            *(
                sync_to_async(record_same_event, thread_sensitive=False)(claim_date, key, token)
                for claim_date, key, token in claims
            )
        )

        event_count = await sync_to_async(
            ProcessedSubmissionEvent.objects.filter(chat_id=user_id, message_id=101).count
        )()
        failed_counts = await sync_to_async(
            lambda: list(DailyChallenge.objects.filter(user=user).values_list("failed_submission_count", flat=True))
        )()
        self.assertEqual(sum(result.get("recorded") is True for result in results), 1)
        self.assertEqual(sum(result.get("error") == "duplicate_event" for result in results), 1)
        self.assertEqual(event_count, 1)
        self.assertEqual(sum(failed_counts), 1)

    async def test_retry_after_transient_verifier_error_remains_processable(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user, date=today, challenge_key="transient-retry", title="Retry test"
        )
        verifier = AsyncMock(
            side_effect=[RuntimeError("temporary verifier failure"), {"ok": False, "score": 0.1, "reason": "incomplete"}]
        )

        with patch.object(submission, "verify_submission", new=verifier):
            await submission.handle_submission(FakeMessage(user_id, 81), FakeState())
            await submission.handle_submission(FakeMessage(user_id, 81), FakeState())

        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)
        event_count = await sync_to_async(
            ProcessedSubmissionEvent.objects.filter(chat_id=user_id, message_id=81).count
        )()
        self.assertEqual(verifier.await_count, 2)
        self.assertEqual(challenge.failed_submission_count, 1)
        self.assertEqual(event_count, 1)

    async def test_duplicate_successful_message_is_ignored(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user, date=today, challenge_key="successful-replay", title="Success replay"
        )
        verifier = AsyncMock(return_value={"ok": True, "score": 1.0, "reason": "complete"})
        feedback = SimpleNamespace(score=0.8, strengths="clear", weaknesses="", suggestions="test")

        with patch.object(submission, "verify_submission", new=verifier), patch.object(
            submission, "review_code_structured", new=AsyncMock(return_value=(feedback, False))
        ):
            await submission.handle_submission(FakeMessage(user_id, 91), FakeState())
            await submission.handle_submission(FakeMessage(user_id, 91), FakeState())

        attempt_count = await sync_to_async(ChallengeAttempt.objects.filter(user=user, date=today).count)()
        event_count = await sync_to_async(
            ProcessedSubmissionEvent.objects.filter(chat_id=user_id, message_id=91).count
        )()
        self.assertEqual(verifier.await_count, 1)
        self.assertEqual(attempt_count, 1)
        self.assertEqual(event_count, 1)

    async def test_new_user_starts_at_medium_difficulty(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)

        self.assertEqual(user.adaptive_difficulty, "medium")

    async def test_history_uses_evaluation_time_and_only_five_latest_scores(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        now = timezone.now()
        evaluations = [
            (10, 1, 1.0),
            (3, 2, 1.0),
            (4, 3, 1.0),
            (5, 4, 1.0),
            (6, 5, 1.0),
            (1, 10, 0.0),
            (2, 11, 0.0),
        ]
        for date_offset, minute_offset, score in evaluations:
            await self._create_evaluation(
                user,
                today - timedelta(days=date_offset),
                now - timedelta(minutes=minute_offset),
                score,
            )

        recent = await sync_to_async(get_recent_evaluation_scores)(user.id, "medium", now)

        self.assertEqual(recent, [1.0] * 5)

    async def test_older_challenge_evaluated_later_sorts_first_across_midnight(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        midnight = timezone.make_aware(datetime.combine(today, time.min))
        old_challenge_time = midnight + timedelta(minutes=5)
        new_challenge_time = midnight - timedelta(minutes=5)
        await self._create_evaluation(user, today - timedelta(days=1), old_challenge_time, 0.0)
        await self._create_evaluation(user, today, new_challenge_time, 1.0)

        recent = await sync_to_async(get_recent_evaluation_scores)(
            user.id, "medium", midnight + timedelta(minutes=10)
        )

        self.assertEqual(recent, [0.0, 1.0])

    async def test_history_includes_exact_30_day_boundary_and_excludes_older_or_invalid_scores(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        now = timezone.now()
        boundary = now - timedelta(days=30)
        await self._create_evaluation(user, today - timedelta(days=31), boundary, 0.5)
        await self._create_evaluation(user, today - timedelta(days=32), boundary - timedelta(microseconds=1), 0.0)
        await self._create_evaluation(user, today - timedelta(days=1), now - timedelta(minutes=1), 2.0)

        recent = await sync_to_async(get_recent_evaluation_scores)(user.id, "medium", now)

        self.assertEqual(recent, [0.5])

    async def test_medium_evaluation_after_user_moves_to_hard_is_retained_but_not_applied(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        await sync_to_async(BotUser.objects.filter(pk=user.pk).update)(adaptive_difficulty="hard")
        challenge = await self._create_evaluation(
            user, timezone.localdate() - timedelta(days=1), timezone.now(), 1.0, difficulty="medium"
        )
        challenge.adaptive_score = None
        challenge.adaptive_evaluated_at = None
        await sync_to_async(challenge.save)(update_fields=("adaptive_score", "adaptive_evaluated_at"))

        result = await self._apply_evaluation(user, challenge, solved=True, submissions=1)
        await sync_to_async(user.refresh_from_db)()
        retained = await sync_to_async(get_recent_evaluation_scores)(user.id, "medium")

        self.assertIsNone(result)
        self.assertEqual(user.adaptive_difficulty, "hard")
        self.assertEqual(retained[0], 1.0)

    async def test_easy_evaluation_after_user_moves_to_medium_is_retained_but_not_applied(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        challenge = await self._create_evaluation(
            user, timezone.localdate() - timedelta(days=1), timezone.now(), 0.0, difficulty="easy"
        )
        challenge.adaptive_score = None
        challenge.adaptive_evaluated_at = None
        await sync_to_async(challenge.save)(update_fields=("adaptive_score", "adaptive_evaluated_at"))

        result = await self._apply_evaluation(user, challenge, solved=False, submissions=3)
        await sync_to_async(user.refresh_from_db)()
        retained = await sync_to_async(get_recent_evaluation_scores)(user.id, "easy")

        self.assertIsNone(result)
        self.assertEqual(user.adaptive_difficulty, "medium")
        self.assertEqual(retained[0], 0.0)

    async def test_adaptive_constraint_rejects_partial_evaluation_and_accepts_complete(self):
        user, today = await self._create_user_and_challenge("eval-constraint")
        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)

        def partial_update(field_name, value):
            try:
                with transaction.atomic():
                    DailyChallenge.objects.filter(pk=challenge.pk).update(**{field_name: value})
            except IntegrityError:
                return True
            return False

        self.assertTrue(await sync_to_async(partial_update)("adaptive_evaluated_at", timezone.now()))
        self.assertTrue(await sync_to_async(partial_update)("adaptive_score", 0.5))
        updated = await sync_to_async(DailyChallenge.objects.filter(pk=challenge.pk).update)(
            adaptive_evaluated_at=timezone.now(), adaptive_score=0.5
        )
        self.assertEqual(updated, 1)

    async def test_repeated_rejected_submissions_record_one_failed_evaluation(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        await self._seed_evaluated_challenges(user, [0.0, 0.0])
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user,
            date=today,
            challenge_key="failed-today",
            title="Repeated failure challenge",
        )

        results = []
        for message_id in range(1, 4):
            token = await sync_to_async(acquire_submission_claim)(user, today)
            results.append(
                await sync_to_async(challenge_service.record_failed_submission)(
                    user.id, today, token, "failed-today", user.telegram_id, message_id
                )
            )

        await sync_to_async(user.refresh_from_db)()
        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)
        self.assertEqual([result.get("difficulty_change") for result in results], [None, None, "decreased"])
        self.assertEqual(challenge.failed_submission_count, 3)
        self.assertEqual(challenge.adaptive_score, 0.0)
        self.assertIsNotNone(challenge.adaptive_evaluated_at)
        self.assertEqual(user.adaptive_difficulty, "easy")

        token = await sync_to_async(acquire_submission_claim)(user, today)
        await sync_to_async(challenge_service.record_failed_submission)(
            user.id, today, token, "failed-today", user.telegram_id, 4
        )
        await sync_to_async(user.refresh_from_db)()
        self.assertEqual(user.adaptive_difficulty, "easy")

    async def test_expired_claim_is_reclaimed_without_old_token_deleting_it(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        old_token = uuid.uuid4()
        await sync_to_async(SubmissionClaim.objects.create)(
            user=user,
            date=today,
            claim_token=old_token,
            claimed_at=timezone.now() - timedelta(minutes=6),
        )

        new_token = await sync_to_async(acquire_submission_claim)(user, today)
        self.assertIsNotNone(new_token)
        await sync_to_async(release_submission_claim)(user.id, today, old_token)
        exists_after_old_release = await sync_to_async(
            SubmissionClaim.objects.filter(user=user, date=today, claim_token=new_token).exists
        )()
        await sync_to_async(release_submission_claim)(user.id, today, new_token)
        claim_count = await sync_to_async(SubmissionClaim.objects.filter(user=user, date=today).count)()

        self.assertTrue(exists_after_old_release)
        self.assertEqual(claim_count, 0)

    async def test_streak_failure_rolls_back_attempt_creation(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        today = timezone.localdate()
        await sync_to_async(DailyChallenge.objects.create)(
            user=user,
            date=today,
            challenge_key="rollback-key",
            title="Rollback test",
        )

        with patch.object(challenge_service, "_compute_streak_sync", side_effect=RuntimeError("streak calculation failed")):
            with self.assertRaisesRegex(RuntimeError, "streak calculation failed"):
                await sync_to_async(challenge_service.record_challenge_done_and_compute_streak)(user_id, "rollback-key")

        attempt_exists = await sync_to_async(
            ChallengeAttempt.objects.filter(user=user, date=today).exists
        )()
        self.assertFalse(attempt_exists)

    async def test_current_claim_finalizes_once_and_is_consumed(self):
        user, today = await self._create_user_and_challenge("finalize-key")
        token = await sync_to_async(acquire_submission_claim)(user, today)

        result = await sync_to_async(challenge_service.finalize_submission)(
            user.id, today, token, "finalize-key", user.telegram_id, 1
        )

        attempt_count = await sync_to_async(ChallengeAttempt.objects.filter(user=user, date=today).count)()
        claim_count = await sync_to_async(SubmissionClaim.objects.filter(user=user, date=today).count)()
        self.assertTrue(result["created"])
        self.assertEqual(result["streak"], 1)
        self.assertIsInstance(result["processed_event_id"], int)
        event = await sync_to_async(ProcessedSubmissionEvent.objects.get)(pk=result["processed_event_id"])
        self.assertTrue(event.was_successful)
        self.assertEqual(attempt_count, 1)
        self.assertEqual(claim_count, 0)

    async def test_success_after_retries_has_lower_weight_and_duplicate_finalize_is_ignored(self):
        user, today = await self._create_user_and_challenge("weighted-success-key")
        await self._seed_evaluated_challenges(user, [1.0, 1.0])
        await sync_to_async(DailyChallenge.objects.filter(user=user, date=today).update)(
            failed_submission_count=2
        )
        token = await sync_to_async(acquire_submission_claim)(user, today)

        first_result = await sync_to_async(challenge_service.finalize_submission)(
            user.id, today, token, "weighted-success-key", user.telegram_id, 2
        )
        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)
        await sync_to_async(user.refresh_from_db)()
        duplicate_token = await sync_to_async(acquire_submission_claim)(user, today)
        duplicate_result = await sync_to_async(challenge_service.finalize_submission)(
            user.id, today, duplicate_token, "weighted-success-key", user.telegram_id, 3
        )

        self.assertTrue(first_result["created"])
        self.assertAlmostEqual(challenge.adaptive_score, 1 / 3)
        self.assertEqual(user.adaptive_difficulty, "medium")
        self.assertFalse(duplicate_result["created"])
        self.assertEqual(duplicate_result["streak"], first_result["streak"])

    async def test_later_success_updates_evaluation_without_adjusting_twice(self):
        user_id = 700_000 + uuid.uuid4().int % 100_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=user_id)
        await self._seed_evaluated_challenges(user, [0.0, 0.0])
        today = timezone.localdate()
        challenge = await sync_to_async(DailyChallenge.objects.create)(
            user=user,
            date=today,
            challenge_key="eventual-success-key",
            title="Eventually solved challenge",
        )

        for message_id in range(1, 4):
            token = await sync_to_async(acquire_submission_claim)(user, today)
            await sync_to_async(challenge_service.record_failed_submission)(
                user.id, today, token, challenge.challenge_key, user.telegram_id, message_id
            )
        await sync_to_async(user.refresh_from_db)()
        self.assertEqual(user.adaptive_difficulty, "easy")

        token = await sync_to_async(acquire_submission_claim)(user, today)
        result = await sync_to_async(challenge_service.finalize_submission)(
            user.id, today, token, challenge.challenge_key, user.telegram_id, 4
        )
        await sync_to_async(challenge.refresh_from_db)()
        await sync_to_async(user.refresh_from_db)()

        self.assertTrue(result["created"])
        self.assertNotIn("difficulty_change", result)
        self.assertAlmostEqual(challenge.adaptive_score, 0.25)
        self.assertEqual(user.adaptive_difficulty, "easy")

    async def test_two_parallel_finalizers_with_one_token_create_one_attempt(self):
        user, today = await self._create_user_and_challenge("parallel-finalize-key")
        await self._seed_evaluated_challenges(user, [1.0, 1.0])
        token = await sync_to_async(acquire_submission_claim)(user, today)
        barrier = threading.Barrier(2)

        def finalize_after_barrier():
            barrier.wait(timeout=3)
            return run_and_close_thread_connections(
                challenge_service.finalize_submission,
                user.id,
                today,
                token,
                "parallel-finalize-key",
                user.telegram_id,
                5,
            )

        results = await asyncio.gather(
            sync_to_async(finalize_after_barrier, thread_sensitive=False)(),
            sync_to_async(finalize_after_barrier, thread_sensitive=False)(),
        )

        self.assertEqual(sum(result.get("created") is True for result in results), 1)
        self.assertEqual(sum(result.get("error") == "claim_lost" for result in results), 1)
        attempt_count = await sync_to_async(ChallengeAttempt.objects.filter(user=user, date=today).count)()
        self.assertEqual(attempt_count, 1)
        await sync_to_async(user.refresh_from_db)()
        self.assertEqual(user.adaptive_difficulty, "hard")

    async def test_concurrent_matching_level_evaluations_change_difficulty_once(self):
        user, today = await self._create_user_and_challenge("concurrent-level-today")
        tomorrow = today + timedelta(days=1)
        await self._seed_evaluated_challenges(user, [1.0, 1.0])
        await sync_to_async(DailyChallenge.objects.create)(
            user=user,
            date=tomorrow,
            challenge_key="concurrent-level-tomorrow",
            title="Concurrent next-day challenge",
            difficulty="medium",
        )
        today_token = await sync_to_async(acquire_submission_claim)(user, today)
        tomorrow_token = await sync_to_async(acquire_submission_claim)(user, tomorrow)
        barrier = threading.Barrier(2)

        def finalize(date, token, key, message_id):
            barrier.wait(timeout=3)
            return run_and_close_thread_connections(
                challenge_service.finalize_submission,
                user.id,
                date,
                token,
                key,
                user.telegram_id,
                message_id,
            )

        results = await asyncio.gather(
            sync_to_async(finalize, thread_sensitive=False)(
                today, today_token, "concurrent-level-today", 121
            ),
            sync_to_async(finalize, thread_sensitive=False)(
                tomorrow, tomorrow_token, "concurrent-level-tomorrow", 122
            ),
        )

        await sync_to_async(user.refresh_from_db)()
        evaluation_count = await sync_to_async(
            DailyChallenge.objects.filter(user=user, adaptive_evaluated_at__isnull=False).count
        )()
        attempt_count = await sync_to_async(ChallengeAttempt.objects.filter(user=user).count)()
        self.assertTrue(all(result.get("created") is True for result in results))
        self.assertEqual(user.adaptive_difficulty, "hard")
        self.assertEqual(evaluation_count, 4)
        self.assertEqual(attempt_count, 2)

    async def test_existing_attempt_is_not_duplicated_and_current_claim_is_consumed(self):
        user, today = await self._create_user_and_challenge("duplicate-attempt-key")
        await sync_to_async(ChallengeAttempt.objects.create)(
            user=user,
            date=today,
            challenge_key="duplicate-attempt-key",
        )
        token = await sync_to_async(acquire_submission_claim)(user, today)

        result = await sync_to_async(challenge_service.finalize_submission)(
            user.id, today, token, "duplicate-attempt-key", user.telegram_id, 6
        )

        attempt_count = await sync_to_async(ChallengeAttempt.objects.filter(user=user, date=today).count)()
        claim_count = await sync_to_async(SubmissionClaim.objects.filter(user=user, date=today).count)()
        self.assertFalse(result["created"])
        self.assertEqual(attempt_count, 1)
        self.assertEqual(claim_count, 0)

    async def test_finalization_rolls_back_attempt_and_claim_consumption_on_streak_error(self):
        user, today = await self._create_user_and_challenge("finalize-rollback-key")
        await self._seed_evaluated_challenges(user, [1.0, 1.0])
        token = await sync_to_async(acquire_submission_claim)(user, today)
        with patch.object(challenge_service, "_compute_streak_sync", side_effect=RuntimeError("streak calculation failed")):
            with self.assertRaisesRegex(RuntimeError, "streak calculation failed"):
                await sync_to_async(challenge_service.finalize_submission)(
                    user.id, today, token, "finalize-rollback-key", user.telegram_id, 7
                )

        attempt_count = await sync_to_async(ChallengeAttempt.objects.filter(user=user, date=today).count)()
        claim_exists = await sync_to_async(SubmissionClaim.objects.filter(user=user, date=today, claim_token=token).exists)()
        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user, date=today)
        event_count = await sync_to_async(
            ProcessedSubmissionEvent.objects.filter(chat_id=user.telegram_id, message_id=7).count
        )()
        await sync_to_async(user.refresh_from_db)()
        self.assertEqual(attempt_count, 0)
        self.assertTrue(claim_exists)
        self.assertEqual(event_count, 0)
        self.assertIsNone(challenge.adaptive_evaluated_at)
        self.assertIsNone(challenge.adaptive_score)
        self.assertEqual(user.adaptive_difficulty, "medium")

    async def test_unique_claim_constraint_rejects_duplicate_rows(self):
        user, today = await self._create_user_and_challenge("unique-claim-key")
        await sync_to_async(SubmissionClaim.objects.create)(user=user, date=today)

        def duplicate_insert_is_rejected():
            try:
                with transaction.atomic():
                    SubmissionClaim.objects.create(user=user, date=today)
            except IntegrityError:
                return True
            return False

        self.assertTrue(await sync_to_async(duplicate_insert_is_rejected)())

    async def test_reclaimed_old_token_cannot_finalize_or_release_new_claim(self):
        user, today = await self._create_user_and_challenge("reclaim-key")
        old_token = uuid.uuid4()
        await sync_to_async(SubmissionClaim.objects.create)(
            user=user,
            date=today,
            claim_token=old_token,
            claimed_at=timezone.now() - timedelta(minutes=6),
        )
        current_token = await sync_to_async(acquire_submission_claim)(user, today)

        old_result = await sync_to_async(challenge_service.finalize_submission)(
            user.id, today, old_token, "reclaim-key", user.telegram_id, 8
        )
        await sync_to_async(release_submission_claim)(user.id, today, old_token)
        current_claim_exists = await sync_to_async(
            SubmissionClaim.objects.filter(user=user, date=today, claim_token=current_token).exists
        )()
        attempt_exists = await sync_to_async(ChallengeAttempt.objects.filter(user=user, date=today).exists)()

        self.assertEqual(old_result, {"error": "claim_lost"})
        self.assertTrue(current_claim_exists)
        self.assertFalse(attempt_exists)

    async def test_only_one_concurrent_reclaimer_wins_expired_claim(self):
        user, today = await self._create_user_and_challenge("concurrent-reclaim-key")
        await sync_to_async(SubmissionClaim.objects.create)(
            user=user,
            date=today,
            claim_token=uuid.uuid4(),
            claimed_at=timezone.now() - timedelta(minutes=6),
        )
        barrier = threading.Barrier(2)

        def acquire_after_barrier(target_user, claim_date):
            barrier.wait(timeout=3)
            return run_and_close_thread_connections(acquire_submission_claim, target_user, claim_date)

        results = await asyncio.gather(
            sync_to_async(acquire_after_barrier, thread_sensitive=False)(user, today),
            sync_to_async(acquire_after_barrier, thread_sensitive=False)(user, today),
        )

        self.assertEqual(sum(token is not None for token in results), 1)
        claim_count = await sync_to_async(SubmissionClaim.objects.filter(user=user, date=today).count)()
        self.assertEqual(claim_count, 1)


if __name__ == "__main__":
    unittest.main()
