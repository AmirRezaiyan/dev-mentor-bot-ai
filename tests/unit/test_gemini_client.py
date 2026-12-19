import asyncio
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from tests import support
from bot.services import gemini_client


class GeminiClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_gemini_call_is_bounded_by_configured_timeout(self):
        async def slow_sync_call(*args, **kwargs):
            await asyncio.sleep(1)
            return "late response"

        with patch.object(gemini_client.settings, "AI_REQUEST_TIMEOUT", 0.01), patch.object(
            gemini_client, "sync_to_async", return_value=slow_sync_call
        ), patch.object(gemini_client, "_genai_mod", object()):
            result = await gemini_client.call_gemini("test prompt")

        self.assertIn("timed out", result)

    async def test_sync_sdk_client_receives_http_timeout_in_milliseconds(self):
        captured = {}

        class FakeModels:
            def generate_content(self, **kwargs):
                return SimpleNamespace(text="ok")

        class FakeClient:
            def __init__(self, **kwargs):
                captured.update(kwargs)
                self.models = FakeModels()

            def close(self):
                captured["close_calls"] = captured.get("close_calls", 0) + 1

        with patch.object(gemini_client.settings, "AI_REQUEST_TIMEOUT", 0.025), patch.object(
            gemini_client, "API_KEY", "test-key"
        ), patch.object(
            gemini_client, "_genai_mod", SimpleNamespace(Client=FakeClient)
        ):
            result = await gemini_client.call_gemini("test prompt")

        self.assertEqual(result, "ok")
        self.assertEqual(captured["api_key"], "test-key")
        self.assertEqual(captured["http_options"]["timeout"], 25)
        self.assertEqual(captured["close_calls"], 1)


    async def test_sync_sdk_client_is_closed_when_generation_fails(self):
        captured = {}

        class FakeModels:
            def generate_content(self, **kwargs):
                raise RuntimeError("simulated provider failure")

        class FakeClient:
            def __init__(self, **kwargs):
                self.models = FakeModels()

            def close(self):
                captured["close_calls"] = captured.get("close_calls", 0) + 1

        with patch.object(gemini_client.settings, "AI_REQUEST_TIMEOUT", 0.025), patch.object(
            gemini_client, "API_KEY", "test-key"
        ), patch.object(
            gemini_client, "_genai_mod", SimpleNamespace(Client=FakeClient)
        ):
            result = await gemini_client.call_gemini("test prompt")

        self.assertIn("خطا در فراخوانی Gemini", result)
        self.assertIn("simulated provider failure", result)
        self.assertEqual(captured["close_calls"], 1)

    async def test_rate_limited_direct_gemini_call_does_not_contact_provider(self):
        with patch(
            "bot.services.ai_rate_limit_service.allow_ai_request",
            new=AsyncMock(return_value=False),
        ) as limiter, patch.object(gemini_client, "_genai_mod", None):
            result = await gemini_client.call_gemini("test prompt", telegram_id=456)

        limiter.assert_awaited_once_with(456)
        self.assertIn("محدودیت درخواست‌های هوش مصنوعی", result)



if __name__ == "__main__":
    unittest.main()
