import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from asgiref.sync import sync_to_async
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aiogram.types import Document

from tests import support  # Initializes Django and an isolated in-memory test database.
from bot.models import BotUser, SubmissionClaim
from bot.handlers import submission


class FakeState:
    def __init__(self):
        self.cleared = False
        self.current = submission.ChallengeSubmission.awaiting_submission.state
        self.data = {"challenge_key": "today-key", "submission_session_id": "test-session"}

    async def get_state(self):
        return self.current

    async def get_data(self):
        return self.data

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def clear(self):
        self.cleared = True


class FakeMessage:
    def __init__(self, text=None, document=None, user_id=73, message_id=1):
        self.text = text
        self.document = document
        self.bot = None
        self.from_user = SimpleNamespace(id=user_id, username="tester")
        self.chat = SimpleNamespace(id=user_id)
        self.message_id = message_id
        self.answers = []

    async def answer(self, text, **kwargs):
        self.answers.append(text)


class SubmissionHandlerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = SimpleNamespace(id=1, telegram_id=73, experience_level="junior")
        self.challenge = SimpleNamespace(challenge_key="today-key")
        self.feedback = SimpleNamespace(score=0.8, strengths="clear", weaknesses="", suggestions="test")
        self.state = FakeState()
        self.sync_adapter = patch.object(submission, "sync_to_async", self._sync_to_async)
        self.sync_adapter.start()
        self.addCleanup(self.sync_adapter.stop)
        failed_submission_recorder = patch.object(
            submission,
            "record_failed_submission",
            return_value={"recorded": True, "failed_submission_count": 1},
        )
        self.failed_submission_recorder_mock = failed_submission_recorder.start()
        self.addCleanup(failed_submission_recorder.stop)
        processed_check = patch.object(submission, "has_processed_submission_event", return_value=False)
        processed_check.start()
        self.addCleanup(processed_check.stop)

    @staticmethod
    def _sync_to_async(func, **kwargs):
        async def run(*args, **inner_kwargs):
            return func(*args, **inner_kwargs)
        return run

    def _database_mocks(self, *, completed=False):
        user_query = Mock()
        user_query.first.return_value = self.user
        challenge_query = Mock()
        challenge_query.first.return_value = self.challenge
        attempt_query = Mock()
        attempt_query.exists.return_value = completed
        return (
            patch.object(submission.BotUser.objects, "filter", return_value=user_query),
            patch.object(submission.DailyChallenge.objects, "filter", return_value=challenge_query),
            patch.object(submission.ChallengeAttempt.objects, "filter", return_value=attempt_query),
            patch.object(submission, "acquire_submission_claim", return_value="claim-token"),
            patch.object(submission, "release_submission_claim"),
            patch.object(submission, "finalize_submission", return_value={"created": True, "streak": 2}),
        )

    def _start_database_mocks(self, *, completed=False):
        patches = self._database_mocks(completed=completed)
        mocks = [item.start() for item in patches]
        for item in patches:
            self.addCleanup(item.stop)
        return mocks

    async def test_plain_text_submission_is_verified_recorded_and_clears_state(self):
        message = FakeMessage(text="def solve():\n    return 42")
        database_mocks = self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": True, "score": 1, "reason": ""}))
        reviewer = patch.object(submission, "review_code_structured", AsyncMock(return_value=(self.feedback, False)))
        verifier_mock = verifier.start()
        reviewer_mock = reviewer.start()
        for item in (verifier, reviewer):
            self.addCleanup(item.stop)

        await submission.handle_submission(message, self.state)

        verifier_mock.assert_awaited_once_with(self.user, self.challenge, message.text)
        database_mocks[-1].assert_called_once_with(
            1, submission.timezone.localdate(), "claim-token", "today-key", 73, 1
        )
        reviewer_mock.assert_awaited_once()
        database_mocks[-2].assert_not_called()
        self.assertTrue(self.state.cleared)
        self.assertIn("امتیاز راه‌حل", message.answers[-1])
        self.assertIn("روزهای پیاپی تمرین: ۲", message.answers[-1])

    async def test_already_completed_submission_skips_expensive_ai(self):
        message = FakeMessage(text="print('solution')")
        database_mocks = self._start_database_mocks(completed=True)
        verifier = patch.object(submission, "verify_submission", AsyncMock())
        verifier_mock = verifier.start()
        self.addCleanup(verifier.stop)

        await submission.handle_submission(message, self.state)

        verifier_mock.assert_not_awaited()
        database_mocks[3].assert_not_called()
        database_mocks[-1].assert_not_called()
        self.assertTrue(self.state.cleared)
        self.assertTrue(any("قبلاً ثبت" in answer for answer in message.answers))

    async def test_failed_claim_acquisition_stops_before_verification(self):
        database_mocks = self._start_database_mocks()
        database_mocks[3].return_value = None
        verifier = patch.object(submission, "verify_submission", AsyncMock())
        verifier_mock = verifier.start()
        self.addCleanup(verifier.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        verifier_mock.assert_not_awaited()
        database_mocks[-1].assert_not_called()
        database_mocks[-2].assert_not_called()
        self.assertFalse(self.state.cleared)
        self.assertEqual(self.state.current, submission.ChallengeSubmission.awaiting_submission.state)
        self.assertTrue(any("در حال بررسی" in answer for answer in message.answers))

    async def test_rejected_verification_records_failure_and_keeps_submission_state(self):
        database_mocks = self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": False, "score": 0.4, "reason": "incomplete"}))
        verifier.start()
        self.addCleanup(verifier.stop)
        message = FakeMessage(text="print('partial')")

        await submission.handle_submission(message, self.state)

        self.failed_submission_recorder_mock.assert_called_once_with(
            1, submission.timezone.localdate(), "claim-token", "today-key", 73, 1
        )
        database_mocks[-2].assert_not_called()
        database_mocks[-1].assert_not_called()
        self.assertFalse(self.state.cleared)
        self.assertTrue(any("مرتبط یا کامل نیست" in answer for answer in message.answers))

    async def test_failed_result_notifies_only_when_difficulty_decreases(self):
        self._start_database_mocks()
        self.failed_submission_recorder_mock.return_value = {
            "recorded": True,
            "failed_submission_count": 3,
            "difficulty_change": "decreased",
        }
        verifier = patch.object(
            submission,
            "verify_submission",
            AsyncMock(return_value={"ok": False, "score": 0.1, "reason": "incomplete"}),
        )
        verifier.start()
        self.addCleanup(verifier.stop)
        message = FakeMessage(text="print('partial')")

        await submission.handle_submission(message, self.state)

        self.assertIn("تمرین‌های بعدی کمی ساده‌تر", message.answers[-1])
        self.assertFalse(self.state.cleared)

    async def test_successful_result_notifies_when_difficulty_increases(self):
        database_mocks = self._start_database_mocks()
        database_mocks[-1].return_value["difficulty_change"] = "increased"
        verifier = patch.object(
            submission,
            "verify_submission",
            AsyncMock(return_value={"ok": True, "score": 1, "reason": "complete"}),
        )
        reviewer = patch.object(
            submission,
            "review_code_structured",
            AsyncMock(return_value=(self.feedback, False)),
        )
        verifier.start()
        reviewer.start()
        self.addCleanup(verifier.stop)
        self.addCleanup(reviewer.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        self.assertIn("تمرین‌های بعدی کمی چالش‌برانگیزتر", message.answers[-1])

    async def test_successful_roadmap_challenge_notifies_completion(self):
        database_mocks = self._start_database_mocks()
        database_mocks[-1].return_value["roadmap_node_completed"] = True
        verifier = patch.object(
            submission,
            "verify_submission",
            AsyncMock(return_value={"ok": True, "score": 1, "reason": "complete"}),
        )
        reviewer = patch.object(
            submission,
            "review_code_structured",
            AsyncMock(return_value=(self.feedback, False)),
        )
        verifier.start()
        reviewer.start()
        self.addCleanup(verifier.stop)
        self.addCleanup(reviewer.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        self.assertIn("یک مرحله از مسیر یادگیری‌ات هم تکمیل شد", message.answers[-1])

    async def test_malformed_verification_result_releases_claim_without_finalizing(self):
        database_mocks = self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": "false", "score": 0.4}))
        verifier.start()
        self.addCleanup(verifier.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        database_mocks[-2].assert_called_once()
        database_mocks[-1].assert_not_called()
        self.assertFalse(self.state.cleared)
        self.assertFalse(any("آفرین" in answer for answer in message.answers))
        self.assertTrue(any("هیچ تلاشی ثبت نشد" in answer for answer in message.answers))

    async def test_invalid_verifier_result_is_not_recorded_as_a_failed_attempt(self):
        database_mocks = self._start_database_mocks()
        verifier = patch.object(
            submission,
            "verify_submission",
            AsyncMock(return_value={"ok": False, "score": 0.0, "reason": "invalid", "valid": False}),
        )
        verifier.start()
        self.addCleanup(verifier.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        database_mocks[-2].assert_called_once()
        database_mocks[-1].assert_not_called()
        self.failed_submission_recorder_mock.assert_not_called()
        self.assertFalse(self.state.cleared)
        self.assertTrue(any("هیچ تلاشی ثبت نشد" in answer for answer in message.answers))

    async def test_malformed_finalizer_result_is_never_reported_as_success(self):
        database_mocks = self._start_database_mocks()
        database_mocks[-1].return_value = {"created": True, "streak": "two"}
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": True, "score": 1, "reason": ""}))
        reviewer = patch.object(submission, "review_code_structured", AsyncMock())
        verifier.start()
        reviewer_mock = reviewer.start()
        self.addCleanup(verifier.stop)
        self.addCleanup(reviewer.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        reviewer_mock.assert_not_awaited()
        self.assertTrue(self.state.cleared)
        self.assertFalse(any("آفرین" in answer for answer in message.answers))
        self.assertTrue(any("روزهای پیاپی تمرین" in answer for answer in message.answers))

    async def test_claim_lost_during_finalization_is_not_reported_as_success(self):
        database_mocks = self._start_database_mocks()
        database_mocks[-1].return_value = {"error": "claim_lost"}
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": True, "score": 1, "reason": ""}))
        reviewer = patch.object(submission, "review_code_structured", AsyncMock())
        verifier.start()
        reviewer_mock = reviewer.start()
        self.addCleanup(verifier.stop)
        self.addCleanup(reviewer.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        reviewer_mock.assert_not_awaited()
        database_mocks[-2].assert_called_once()
        self.assertTrue(self.state.cleared)
        self.assertFalse(any("آفرین" in answer for answer in message.answers))

    async def test_missing_user_and_daily_challenge_clear_state_without_ai(self):
        database_mocks = self._start_database_mocks()
        database_mocks[0].return_value.first.return_value = None
        verifier = patch.object(submission, "verify_submission", AsyncMock())
        verifier_mock = verifier.start()
        self.addCleanup(verifier.stop)
        missing_user_message = FakeMessage(text="print('solution')")

        await submission.handle_submission(missing_user_message, self.state)

        verifier_mock.assert_not_awaited()
        self.assertTrue(self.state.cleared)
        self.assertTrue(any("کاربری پیدا نشد" in answer for answer in missing_user_message.answers))

        self.state = FakeState()
        database_mocks[0].return_value.first.return_value = self.user
        database_mocks[1].return_value.first.return_value = None
        missing_challenge_message = FakeMessage(text="print('solution')")

        await submission.handle_submission(missing_challenge_message, self.state)

        verifier_mock.assert_not_awaited()
        self.assertTrue(self.state.cleared)
        self.assertTrue(any("تمرینی برای امروز" in answer for answer in missing_challenge_message.answers))

    async def test_feedback_failure_does_not_undo_successful_completion(self):
        database_mocks = self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": True, "score": 1, "reason": ""}))
        reviewer = patch.object(submission, "review_code_structured", AsyncMock(side_effect=RuntimeError("feedback service down")))
        verifier.start()
        reviewer.start()
        self.addCleanup(verifier.stop)
        self.addCleanup(reviewer.stop)
        message = FakeMessage(text="print('solution')")

        await submission.handle_submission(message, self.state)

        database_mocks[-1].assert_called_once()
        database_mocks[-2].assert_not_called()
        self.assertTrue(self.state.cleared)
        self.assertTrue(any("آفرین" in answer for answer in message.answers))
        self.assertTrue(any("تولید بازخورد تکمیلی فعلاً ممکن نیست" in answer for answer in message.answers))


    async def test_claim_is_released_when_fsm_metadata_cannot_be_persisted(self):
        message = FakeMessage(text="print('solution')")
        database_mocks = self._start_database_mocks()
        self.state.update_data = AsyncMock(side_effect=RuntimeError("Redis unavailable"))
        verifier = patch.object(submission, "verify_submission", AsyncMock())
        verifier_mock = verifier.start()
        self.addCleanup(verifier.stop)

        await submission.handle_submission(message, self.state)

        database_mocks[-2].assert_called_once_with(
            1,
            submission.timezone.localdate(),
            "claim-token",
        )
        verifier_mock.assert_not_awaited()
        database_mocks[-1].assert_not_called()
        self.assertTrue(self.state.cleared)
        self.assertTrue(any("آماده‌سازی ارسال کامل نشد" in answer for answer in message.answers))

    async def test_file_download_failure_is_reported_without_verification(self):
        document = Document(file_id="file-id", file_unique_id="unique-id", file_name="solution.py", file_size=20)
        bot = SimpleNamespace(download=AsyncMock(side_effect=OSError("network")))
        message = FakeMessage(document=document)
        message.bot = bot
        self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock())
        verifier_mock = verifier.start()
        self.addCleanup(verifier.stop)

        await submission.handle_submission(message, self.state)

        bot.download.assert_awaited_once()
        self.assertIs(bot.download.await_args.args[0], document)
        self.assertEqual(Path(bot.download.await_args.kwargs["destination"]).name, "submission.txt")
        verifier_mock.assert_not_awaited()
        self.assertTrue(any("نتوانستم فایل را بخوانم" in answer for answer in message.answers))
        self.assertTrue(self.state.cleared)

    async def test_declared_oversized_file_is_rejected_before_download(self):
        document = Document(file_id="file-id", file_unique_id="unique-id", file_name="solution.py", file_size=200_001)
        bot = SimpleNamespace(download=AsyncMock())
        message = FakeMessage(document=document)
        message.bot = bot
        self._start_database_mocks()

        await submission.handle_submission(message, self.state)

        bot.download.assert_not_awaited()
        self.assertTrue(any("بیشتر از حد مجاز" in answer for answer in message.answers))
        self.assertTrue(self.state.cleared)

    async def test_unsupported_file_extension_is_rejected(self):
        document = Document(file_id="file-id", file_unique_id="unique-id", file_name="payload.exe", file_size=10)
        bot = SimpleNamespace(download=AsyncMock())
        message = FakeMessage(document=document)
        message.bot = bot
        self._start_database_mocks()

        await submission.handle_submission(message, self.state)

        bot.download.assert_not_awaited()
        self.assertTrue(any("پشتیبانی نمی‌شود" in answer for answer in message.answers))
        self.assertTrue(self.state.cleared)

    async def test_valid_python_file_uses_aiogram_bot_download_and_is_submitted(self):
        async def write_submission(file, destination=None, **kwargs):
            self.assertIs(file, document)
            Path(destination).write_text("print('solution')", encoding="utf-8")

        document = Document(file_id="file-id", file_unique_id="unique-id", file_name="solution.py", file_size=20)
        bot = SimpleNamespace(download=AsyncMock(side_effect=write_submission))
        message = FakeMessage(document=document)
        message.bot = bot
        self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": True, "score": 1, "reason": ""}))
        reviewer = patch.object(submission, "review_code_structured", AsyncMock(return_value=(self.feedback, False)))
        verifier_mock = verifier.start()
        reviewer_mock = reviewer.start()
        for item in (verifier, reviewer):
            self.addCleanup(item.stop)

        await submission.handle_submission(message, self.state)

        bot.download.assert_awaited_once()
        self.assertIs(bot.download.await_args.args[0], document)
        self.assertEqual(Path(bot.download.await_args.kwargs["destination"]).name, "submission.txt")
        verifier_mock.assert_awaited_once_with(self.user, self.challenge, "print('solution')")
        reviewer_mock.assert_awaited_once()
        self.assertTrue(self.state.cleared)

    async def test_database_recording_failure_releases_claim_and_clears_state(self):
        message = FakeMessage(text="print('solution')")
        database_mocks = self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock(return_value={"ok": True, "score": 1, "reason": ""}))
        database_mocks[-1].side_effect = RuntimeError("database unavailable")
        verifier.start()
        self.addCleanup(verifier.stop)
        release_mock = database_mocks[-2]

        await submission.handle_submission(message, self.state)

        release_mock.assert_called_once()
        self.assertTrue(self.state.cleared)
        self.assertTrue(any("ثبت نتیجه انجام نشد" in answer for answer in message.answers))

    async def test_actual_download_size_is_enforced(self):
        async def write_oversized(file, destination=None, **kwargs):
            Path(destination).write_bytes(b"x" * 200_001)

        document = Document(file_id="file-id", file_unique_id="unique-id")
        bot = SimpleNamespace(download=write_oversized)
        result = await submission._read_document_text(SimpleNamespace(document=document, bot=bot))
        self.assertIsNone(result)

    async def test_user_filename_cannot_escape_temporary_directory(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside, "escaped.txt")

            async def write_submission(file, destination=None, **kwargs):
                Path(destination).write_text("print('safe')", encoding="utf-8")

            document = Document(file_id="file-id", file_unique_id="unique-id", file_name="../../escaped.txt", file_size=20)
            bot = SimpleNamespace(download=write_submission)
            result = await submission._read_document_text(SimpleNamespace(document=document, bot=bot))

            self.assertEqual(result, "print('safe')")
            self.assertFalse(target.exists())

    async def test_verification_failure_clears_state_and_does_not_record_attempt(self):
        message = FakeMessage(text="print('solution')")
        database_mocks = self._start_database_mocks()
        verifier = patch.object(submission, "verify_submission", AsyncMock(side_effect=RuntimeError("AI unavailable")))
        verifier_mock = verifier.start()
        self.addCleanup(verifier.stop)

        await submission.handle_submission(message, self.state)

        database_mocks[-1].assert_not_called()
        database_mocks[-2].assert_called_once()
        self.assertTrue(self.state.cleared)
        self.assertTrue(any("هنگام بررسی کد مشکلی پیش آمد" in answer for answer in message.answers))

    async def test_unsupported_submission_message_uses_submission_keyboard(self):
        message = FakeMessage(text=None)

        await submission.reject_unsupported_submission(message)

        self.assertTrue(message.answers)

    async def test_cancel_command_clears_pending_submission(self):
        cancel = getattr(submission, "cancel_submission", None)
        self.assertIsNotNone(cancel, "submission handler should expose a dedicated cancel path")
        message = FakeMessage(text="/cancel")

        await cancel(message, self.state)

        self.assertTrue(self.state.cleared)
        self.assertTrue(message.answers)

    async def test_cancel_command_releases_pending_claim_using_internal_user_id(self):
        telegram_id = 9_000_000_000 + uuid4().int % 1_000_000_000
        user = await sync_to_async(BotUser.objects.create)(telegram_id=telegram_id)
        token = uuid4()
        claim = await sync_to_async(SubmissionClaim.objects.create)(
            user=user,
            date=submission.timezone.localdate(),
            claim_token=token,
        )
        self.state.data["claim_token"] = str(token)
        message = FakeMessage(text="/cancel", user_id=telegram_id)

        with patch.object(submission, "sync_to_async", sync_to_async):
            await submission.cancel_submission(message, self.state)

        claim_exists = await sync_to_async(
            lambda: SubmissionClaim.objects.filter(pk=claim.pk).exists()
        )()
        self.assertFalse(claim_exists)
        self.assertTrue(self.state.cleared)

    async def test_fsm_is_cleared_even_if_terminal_telegram_response_fails(self):
        self._start_database_mocks()
        message = FakeMessage(text="")
        message.answer = AsyncMock(side_effect=RuntimeError("Telegram unavailable"))

        with self.assertRaisesRegex(RuntimeError, "Telegram unavailable"):
            await submission.handle_submission(message, self.state)

        self.assertTrue(self.state.cleared)


    async def test_missing_or_invalid_reported_file_size_is_rejected_before_download(self):
        for size in (None, True, -1):
            document = SimpleNamespace(file_id="file-id", file_size=size)
            bot = SimpleNamespace(download=AsyncMock())
            message = SimpleNamespace(document=document, bot=bot)
            result = await submission._read_document_text(message)
            self.assertIsNone(result)
            bot.download.assert_not_awaited()

    async def test_declared_file_size_over_limit_is_rejected_before_download(self):
        document = SimpleNamespace(file_id="file-id", file_size=200_001)
        bot = SimpleNamespace(download=AsyncMock())
        result = await submission._read_document_text(SimpleNamespace(document=document, bot=bot))
        self.assertIsNone(result)
        bot.download.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
