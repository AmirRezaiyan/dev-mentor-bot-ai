import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from tests import support
from bot.services import challenge_service


class SubmissionVerificationTests(unittest.IsolatedAsyncioTestCase):
    async def _verify(self, response):
        user = SimpleNamespace(telegram_id=123)
        challenge = SimpleNamespace(title="Build a binary search tree", description="Implement insertion.")
        with patch.object(
            challenge_service._provider_manager,
            "generate_with_fallback",
            AsyncMock(return_value=response),
        ):
            return await challenge_service.verify_submission(user, challenge, "unrelated code")

    async def test_string_false_is_rejected_instead_of_becoming_truthy(self):
        result = await self._verify(
            '{"ok":"false","score":0.99,"reason":"Not solved"}'
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["score"], 0.0)

    async def test_string_true_is_rejected_instead_of_becoming_truthy(self):
        result = await self._verify(
            '{"ok":"true","score":1.0,"reason":"Solved"}'
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["score"], 0.0)

    async def test_real_boolean_false_is_preserved(self):
        result = await self._verify(
            '{"ok":false,"score":0.1,"reason":"Not solved"}'
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["score"], 0.1)

    async def test_real_boolean_true_is_preserved(self):
        result = await self._verify(
            '{"ok":true,"score":0.9,"reason":"Solved"}'
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["score"], 0.9)


if __name__ == "__main__":
    unittest.main()
