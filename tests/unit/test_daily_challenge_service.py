import json
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from asgiref.sync import sync_to_async
from tests import support
from bot.models import BotUser, DailyChallenge, LearningRoadmap, LearningSkill, RoadmapNode
from bot.services import challenge_service


class DailyChallengeServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = SimpleNamespace(telegram_id=101, id=1, primary_language="Python", experience_level="junior", goal="testing")

    async def test_valid_json_challenge_is_saved_and_returned(self):
        generated = {"title": "Unique words", "description": "Count unique words.", "hint": "Use a set.", "difficulty": "medium"}
        saved = {**generated, "challenge_key": "unique-words", "date": challenge_service.timezone.localdate()}
        existing = patch.object(challenge_service, "_get_existing_daily_challenge_sync", AsyncMock(return_value=None))
        provider = patch.object(challenge_service._provider_manager, "generate_with_fallback", AsyncMock(return_value=json.dumps(generated)))
        save = patch.object(challenge_service, "_save_daily_challenge_sync", AsyncMock(return_value=SimpleNamespace(**saved)))
        existing.start()
        provider.start()
        save_mock = save.start()
        for item in (existing, provider, save):
            self.addCleanup(item.stop)

        result = await challenge_service.generate_and_get_daily_challenge(self.user)

        self.assertEqual(result["title"], "Unique words")
        save_mock.assert_awaited_once()

    async def test_selected_difficulty_is_sent_to_prompt_and_saved_challenge(self):
        self.user.adaptive_difficulty = "hard"
        generated = {"title": "Graph paths", "description": "Find a shortest path.", "hint": "Use a queue.", "difficulty": "hard"}
        saved = {**generated, "challenge_key": "graph-paths", "date": challenge_service.timezone.localdate(), "difficulty": "hard"}
        existing = patch.object(challenge_service, "_get_existing_daily_challenge_sync", AsyncMock(return_value=None))
        provider = patch.object(challenge_service._provider_manager, "generate_with_fallback", AsyncMock(return_value=json.dumps(generated)))
        save = patch.object(challenge_service, "_save_daily_challenge_sync", AsyncMock(return_value=SimpleNamespace(**saved)))
        existing.start()
        provider_mock = provider.start()
        save_mock = save.start()
        for item in (existing, provider, save):
            self.addCleanup(item.stop)

        result = await challenge_service.generate_and_get_daily_challenge(self.user)

        self.assertIn("Set the challenge difficulty to hard", provider_mock.await_args.args[0])
        self.assertEqual(save_mock.await_args.args[-1], "hard")
        self.assertEqual(result["difficulty"], "hard")

    async def test_mismatched_generated_difficulty_is_rejected(self):
        generated = {"title": "Easy task", "description": "Return a value.", "hint": "Start small.", "difficulty": "easy"}
        existing = patch.object(challenge_service, "_get_existing_daily_challenge_sync", AsyncMock(return_value=None))
        provider = patch.object(challenge_service._provider_manager, "generate_with_fallback", AsyncMock(return_value=json.dumps(generated)))
        save = patch.object(challenge_service, "_save_daily_challenge_sync", AsyncMock())
        existing.start()
        provider.start()
        save_mock = save.start()
        for item in (existing, provider, save):
            self.addCleanup(item.stop)

        with self.assertRaises(challenge_service.DailyChallengeUnavailable):
            await challenge_service.generate_and_get_daily_challenge(self.user)
        save_mock.assert_not_awaited()

    async def test_empty_provider_response_is_rejected_without_database_write(self):
        existing = patch.object(challenge_service, "_get_existing_daily_challenge_sync", AsyncMock(return_value=None))
        provider = patch.object(challenge_service._provider_manager, "generate_with_fallback", AsyncMock(return_value=""))
        save = patch.object(challenge_service, "_save_daily_challenge_sync", AsyncMock())
        existing.start()
        provider.start()
        save_mock = save.start()
        for item in (existing, provider, save):
            self.addCleanup(item.stop)

        with self.assertRaises(challenge_service.DailyChallengeUnavailable):
            await challenge_service.generate_and_get_daily_challenge(self.user)
        save_mock.assert_not_awaited()

    async def test_invalid_json_is_rejected_instead_of_saved_as_challenge(self):
        existing = patch.object(challenge_service, "_get_existing_daily_challenge_sync", AsyncMock(return_value=None))
        provider = patch.object(challenge_service._provider_manager, "generate_with_fallback", AsyncMock(return_value="not json"))
        save = patch.object(challenge_service, "_save_daily_challenge_sync", AsyncMock())
        existing.start()
        provider.start()
        save_mock = save.start()
        for item in (existing, provider, save):
            self.addCleanup(item.stop)

        with self.assertRaises(challenge_service.DailyChallengeUnavailable):
            await challenge_service.generate_and_get_daily_challenge(self.user)
        save_mock.assert_not_awaited()

    async def test_existing_challenge_is_returned_without_regeneration(self):
        self.user.adaptive_difficulty = "hard"
        existing_challenge = SimpleNamespace(
            title="Saved challenge",
            description="Keep this challenge unchanged.",
            hint="Use a set.",
            challenge_key="saved-challenge",
            date=challenge_service.timezone.localdate(),
            difficulty="easy",
        )
        existing = patch.object(challenge_service, "_get_existing_daily_challenge_sync", AsyncMock(return_value=existing_challenge))
        provider = patch.object(challenge_service._provider_manager, "generate_with_fallback", AsyncMock())
        save = patch.object(challenge_service, "_save_daily_challenge_sync", AsyncMock())
        existing.start()
        provider_mock = provider.start()
        save_mock = save.start()
        for item in (existing, provider, save):
            self.addCleanup(item.stop)

        result = await challenge_service.generate_and_get_daily_challenge(self.user)

        self.assertEqual(result["title"], "Saved challenge")
        self.assertEqual(result["difficulty"], "easy")
        provider_mock.assert_not_awaited()
        save_mock.assert_not_awaited()

    async def test_provider_timeout_is_reported_as_retryable_failure(self):
        existing = patch.object(challenge_service, "_get_existing_daily_challenge_sync", AsyncMock(return_value=None))
        provider = patch.object(challenge_service._provider_manager, "generate_with_fallback", AsyncMock(side_effect=TimeoutError()))
        save = patch.object(challenge_service, "_save_daily_challenge_sync", AsyncMock())
        existing.start()
        provider.start()
        save_mock = save.start()
        for item in (existing, provider, save):
            self.addCleanup(item.stop)

        with self.assertRaises(challenge_service.DailyChallengeUnavailable):
            await challenge_service.generate_and_get_daily_challenge(self.user)
        save_mock.assert_not_awaited()

    async def test_active_roadmap_stage_scopes_challenge_and_keeps_adaptive_difficulty(self):
        user = await sync_to_async(BotUser.objects.create)(
            telegram_id=uuid.uuid4().int % 9_000_000_000 + 1_000_000,
            primary_language="Python",
            experience_level="mid",
            goal="Django backend developer",
            adaptive_difficulty="hard",
        )
        skill = await sync_to_async(LearningSkill.objects.create)(
            key=f"challenge_skill_{uuid.uuid4().hex[:12]}",
            name="Django APIs",
            category="framework",
        )
        roadmap = await sync_to_async(LearningRoadmap.objects.create)(
            user=user,
            target_role="Django backend developer",
            template_key="django_backend",
            template_version=1,
        )
        node = await sync_to_async(RoadmapNode.objects.create)(
            roadmap=roadmap,
            skill=skill,
            node_key="django_api_stage",
            title="Django APIs",
            description="Build API endpoints.",
            objectives=["Validate request data", "Enforce permissions"],
            position=0,
            difficulty="medium",
            status="available",
        )
        generated = {"title": "API task", "description": "Build an endpoint.", "hint": "Validate input.", "difficulty": "hard"}
        provider = patch.object(
            challenge_service._provider_manager,
            "generate_with_fallback",
            AsyncMock(return_value=json.dumps(generated)),
        )
        provider_mock = provider.start()
        self.addCleanup(provider.stop)

        result = await challenge_service.generate_and_get_daily_challenge(user)

        challenge = await sync_to_async(DailyChallenge.objects.get)(user=user)
        prompt = provider_mock.await_args.args[0]
        self.assertEqual(result["difficulty"], "hard")
        self.assertEqual(result["roadmap_node"]["id"], node.pk)
        self.assertEqual(challenge.roadmap_node_id, node.pk)
        self.assertIn("Current roadmap stage: Django APIs", prompt)
        self.assertIn("Validate request data", prompt)


if __name__ == "__main__":
    unittest.main(
    def test_challenge_prompt_includes_skill_gaps_without_overriding_difficulty(self):
        user = SimpleNamespace(primary_language="Python", experience_level="mid", goal="Backend")
        prompt = challenge_service._build_challenge_prompt(
            user,
            difficulty="hard",
            skill_gaps=[{"skill_name": "Error handling", "weakness_score": 0.8, "trend": "declining"}],
        )
        self.assertIn("Error handling", prompt)
        self.assertIn("weakness=0.80", prompt)
        self.assertIn("Do not change the requested overall difficulty", prompt)
        self.assertIn("Difficulty: hard", prompt)

)