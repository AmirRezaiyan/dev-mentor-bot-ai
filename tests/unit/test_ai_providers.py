import json
import unittest
from unittest.mock import AsyncMock, patch

from tests import support
from bot.ai.providers import MockProvider, ProviderManager


class MockProviderDifficultyTests(unittest.IsolatedAsyncioTestCase):
    async def test_generates_distinct_content_and_matching_metadata_for_each_level(self):
        provider = MockProvider()
        results = {}

        for difficulty in ("easy", "medium", "hard"):
            prompt = (
                "Produce a DAILY CHALLENGE in strict JSON format ONLY.\n"
                f"Difficulty: {difficulty}\n"
                "Language: Python\nExperience: mid\nGoal: testing\n"
            )
            results[difficulty] = json.loads(await provider.generate(prompt))

        self.assertEqual({value["difficulty"] for value in results.values()}, {"easy", "medium", "hard"})
        self.assertEqual(len({value["title"] for value in results.values()}), 3)
        self.assertIn("بزرگ‌ترین عدد", results["easy"]["title"])
        self.assertIn("فراوانی", results["medium"]["title"])
        self.assertIn("گراف", results["hard"]["title"])
        self.assertIn("Python", results["easy"]["description"])
        self.assertIn("BFS", results["hard"]["description"])

    async def test_mock_provider_uses_json_profile_for_personalized_advice(self):
        provider = MockProvider()
        prompt = (
            "You are a concise senior software mentor.\n"
            "User profile (JSON):\n"
            '{"language": "Python", "experience": "mid", "goal": "backend APIs"}\n'
            "Advice:"
        )

        result = await provider.generate(prompt)

        self.assertIn("Python", result)
        self.assertIn("backend APIs", result)
        self.assertNotIn("unknown", result)
        self.assertNotIn("general tasks", result)

    async def test_mock_provider_does_not_mistake_verification_for_challenge_generation(self):
        provider = MockProvider()
        prompt = (
            "You are an expert code reviewer. The user was assigned this DAILY CHALLENGE. "
            "Evaluate the submitted code below and return STRICT JSON ONLY with keys ok, score, reason. "
            "Submission: def solve(): return 42"
        )

        result = await provider.generate(prompt)

        self.assertIn("cannot verify submitted solutions", result)
        self.assertFalse(result.lstrip().startswith("{"))

    async def test_rejects_missing_or_unsupported_difficulty(self):
        provider = MockProvider()
        prompt = "DAILY CHALLENGE strict JSON\nDifficulty: expert\nLanguage: Python"

        with self.assertRaisesRegex(ValueError, "explicit"):
            await provider.generate(prompt)

    async def test_provider_manager_blocks_limited_user_before_calling_any_provider(self):
        manager = ProviderManager(provider_names=["mock"])
        with patch(
            "bot.services.ai_rate_limit_service.allow_ai_request",
            new=AsyncMock(return_value=False),
        ) as limiter:
            result = await manager.generate_with_fallback("test prompt", telegram_id=123)

        limiter.assert_awaited_once_with(123)
        self.assertIn("محدودیت درخواست‌های هوش مصنوعی", result)

    async def test_provider_manager_fails_closed_when_limiter_storage_is_unavailable(self):
        manager = ProviderManager(provider_names=["mock"])
        with patch(
            "bot.services.ai_rate_limit_service.allow_ai_request",
            new=AsyncMock(return_value=None),
        ) as limiter:
            result = await manager.generate_with_fallback("test prompt", telegram_id=123)

        limiter.assert_awaited_once_with(123)
        self.assertIn("امکان بررسی محدودیت", result)


if __name__ == "__main__":
    unittest.main()
