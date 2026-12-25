import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests import support
from bot.handlers import code_review
from bot.states import CodeReviewSubmission


class FakeState:
    def __init__(self):
        self.current = None
        self.data = {}

    async def clear(self):
        self.current = None
        self.data = {}

    async def set_state(self, value):
        self.current = value

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def get_data(self):
        return dict(self.data)


class FakeStatus:
    def __init__(self):
        self.edits = []

    async def edit_text(self, text, **kwargs):
        self.edits.append((text, kwargs))


class FakeMessage:
    def __init__(self, text=None, user_id=73):
        self.text = text
        self.document = None
        self.from_user = SimpleNamespace(id=user_id)
        self.answers = []

    async def answer(self, text, **kwargs):
        status = FakeStatus()
        self.answers.append((text, kwargs, status))
        return status


class CodeReviewHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_requires_registered_user_and_enters_review_state(self):
        state = FakeState()
        user = SimpleNamespace(primary_language="Python", experience_level="mid")
        with patch.object(code_review, "_get_user", new=AsyncMock(return_value=user)), patch.object(
            code_review, "clear_active_submission_state", new=AsyncMock(return_value=None)
        ):
            message = FakeMessage()
            await code_review.start_code_review(message, state)
        self.assertEqual(state.current, CodeReviewSubmission.awaiting_code)
        self.assertEqual(state.data["review_language"], "Python")
        self.assertIn("کد", message.answers[0][0])

    async def test_review_input_clears_state_and_delivers_structured_report(self):
        state = FakeState()
        state.current = CodeReviewSubmission.awaiting_code
        state.data = {"review_language": "Python", "review_experience": "mid"}
        user = SimpleNamespace(pk=12)
        report = {
            "score": 0.8, "source": "ai", "summary": "Reviewed", "strengths": ["Clear names"],
            "findings": [], "complexity": {"time": "O(n)", "space": "O(1)"}, "next_steps": [],
        }
        with patch.object(code_review, "_get_user", new=AsyncMock(return_value=user)), patch.object(
            code_review, "review_standalone_code", new=AsyncMock(return_value=report)
        ):
            message = FakeMessage("def add(a, b): return a + b")
            await code_review.handle_code_review_input(message, state)
        self.assertIsNone(state.current)
        self.assertIn("بررسی می‌کنم", message.answers[0][0])
        self.assertIn("گزارش بررسی کد", message.answers[0][2].edits[0][0])

    async def test_unsupported_document_extension_is_rejected_without_download(self):
        state = FakeState()
        state.current = CodeReviewSubmission.awaiting_code
        state.data = {"review_language": "Python", "review_experience": "mid"}
        message = FakeMessage()
        message.document = SimpleNamespace(file_name="payload.exe", file_size=100)
        with patch.object(code_review, "_get_user", new=AsyncMock(return_value=SimpleNamespace(pk=12))):
            await code_review.handle_code_review_input(message, state)
        self.assertIn("پسوند", message.answers[0][0])
        self.assertEqual(state.current, CodeReviewSubmission.awaiting_code)

    async def test_oversized_document_is_rejected_before_download(self):
        state = FakeState()
        state.current = CodeReviewSubmission.awaiting_code
        message = FakeMessage()
        message.document = SimpleNamespace(file_name="payload.py", file_size=200_001)
        with patch.object(code_review, "_get_user", new=AsyncMock(return_value=SimpleNamespace(pk=12))):
            await code_review.handle_code_review_input(message, state)
        self.assertIn("۲۰۰ کیلوبایت", message.answers[0][0])
        self.assertEqual(state.current, CodeReviewSubmission.awaiting_code)

    async def test_submission_claim_cleanup_failure_does_not_replace_active_state(self):
        state = FakeState()
        state.current = "existing"
        with patch.object(code_review, "_get_user", new=AsyncMock(return_value=SimpleNamespace())) , patch.object(
            code_review, "clear_active_submission_state", new=AsyncMock(return_value=False)
        ):
            message = FakeMessage()
            await code_review.start_code_review(message, state)
        self.assertEqual(state.current, "existing")
        self.assertIn("ارسال قبلی هنوز در حال پردازش است", message.answers[0][0])


    async def test_document_with_unknown_size_is_rejected_without_download(self):
        state = FakeState()
        state.current = CodeReviewSubmission.awaiting_code
        state.data = {"review_language": "Python", "review_experience": "mid"}
        message = FakeMessage()
        message.document = SimpleNamespace(file_name="solution.py", file_size=None)
        message.bot = SimpleNamespace(download=AsyncMock())
        with patch.object(code_review, "_get_user", new=AsyncMock(return_value=SimpleNamespace(pk=12))):
            await code_review.handle_code_review_input(message, state)
        message.bot.download.assert_not_awaited()
        self.assertEqual(state.current, CodeReviewSubmission.awaiting_code)
        self.assertIn("نتوانستم محتوای فایل را بخوانم", message.answers[0][0])


if __name__ == "__main__":
    unittest.main()
