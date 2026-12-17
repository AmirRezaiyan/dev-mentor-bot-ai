import os
import asyncio
import time
import logging
import json
import threading
from typing import Optional, List

from asgiref.sync import sync_to_async
from bot.ai.base import AIProvider

_try_import_error = None
_genai = None
try:
    from google import genai
    _genai = genai
except Exception as e:
    _try_import_error = e
    _genai = None

logger = logging.getLogger(__name__)

def _get_setting(name, default=None):
    from django.conf import settings
    return getattr(settings, name, os.getenv(name, default))


class GeminiProvider(AIProvider):
    def __init__(self, model: str = "gemini-2.5-flash"):
        self.model = model
        self.api_key = _get_setting("GEMINI_API_KEY")
        self.request_timeout = float(_get_setting("AI_REQUEST_TIMEOUT", 12))
        self._client = None
        self._client_lock = threading.Lock()

    def _ensure_client(self):
        if _genai is None:
            raise RuntimeError("google.genai SDK not available")
        if self._client is None:
            try:
                with self._client_lock:
                    if self._client is None:
                        if hasattr(_genai, "Client"):
                            timeout_ms = max(1, int(self.request_timeout * 1000))
                            self._client = _genai.Client(
                                api_key=self.api_key,
                                http_options={"timeout": timeout_ms},
                            )
                        else:
                            configure = getattr(_genai, "configure", None)
                            if callable(configure):
                                configure(api_key=self.api_key)
                                self._client = _genai
                            else:
                                self._client = _genai
            except Exception as exc:
                logger.exception("Failed to create genai client: %s", exc)
                raise

    @sync_to_async(thread_sensitive=False)
    def _generate_sync(self, prompt: str):
        self._ensure_client()
        try:
            client = self._client
            if hasattr(client, "models") and hasattr(client.models, "generate_content"):
                resp = client.models.generate_content(
                    model=self.model,
                    contents=[prompt]
                )
                text = getattr(resp, "text", None)
                if text:
                    return text.strip()
                try:
                    gens = getattr(resp, "generations", None)
                    if gens:
                        return getattr(gens[0], "text", str(gens[0])).strip()
                except Exception:
                    pass
                return str(resp)
            if hasattr(client, "generate"):
                resp = client.generate(model=self.model, prompt=prompt)
                return getattr(resp, "text", str(resp)).strip()
            raise RuntimeError("No known generate method available on genai client")
        except Exception as exc:
            logger.exception("Gemini generate error: %s", exc)
            raise

    async def generate(self, prompt: str, *, timeout: int = 12) -> str:
        try:
            return await asyncio.wait_for(self._generate_sync(prompt), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning("Gemini provider timeout")
            raise
        except Exception as exc:
            logger.exception("Gemini provider error: %s", exc)
            raise


class MockProvider(AIProvider):
    async def generate(self, prompt: str, *, timeout: int = 12) -> str:
        await asyncio.sleep(0.1)
        profile = {}
        prompt_lines = prompt.splitlines()
        for index, part in enumerate(prompt_lines):
            key, separator, value = part.strip().partition(":")
            if separator:
                profile[key.lower()] = value.strip()
            if part.strip().lower() in {"user profile (json):", "profile (json):"}:
                if index + 1 < len(prompt_lines):
                    try:
                        parsed_profile = json.loads(prompt_lines[index + 1].strip())
                    except (TypeError, ValueError):
                        parsed_profile = None
                    if isinstance(parsed_profile, dict):
                        profile.update({
                            str(profile_key).lower(): str(profile_value)
                            for profile_key, profile_value in parsed_profile.items()
                        })
        lang = profile.get("language", "unknown")
        difficulty = profile.get("difficulty", "").lower()
        lowered_prompt = prompt.lower()
        if "evaluate the submitted code below" in lowered_prompt:
            # The mock provider must never guess that a submission is solved.
            # Returning non-JSON makes verify_submission fail closed without
            # recording a false failed attempt or accepting unverified code.
            return (
                "⚠️ MockProvider cannot verify submitted solutions. "
                "Configure Gemini to enable challenge evaluation."
            )

        if "daily challenge" in lowered_prompt and "strict json" in lowered_prompt:
            challenges = {
                "easy": {
                    "title": "بزرگ‌ترین عدد فهرست",
                    "description": f"تابعی در {lang} بنویس که بزرگ‌ترین عدد یک فهرست را برگرداند و برای فهرست خالی مقدار مشخصی مثل None برگرداند.",
                    "hint": "یک بار فهرست را پیمایش کن و بزرگ‌ترین مقدار دیده‌شده را نگه دار.",
                },
                "medium": {
                    "title": "شمارش فراوانی واژه‌ها",
                    "description": f"تابعی در {lang} بنویس که فراوانی واژه‌های یک متن را بدون توجه به بزرگی حروف و نشانه‌گذاری برگرداند.",
                    "hint": "متن را نرمال‌سازی کن و برای هر واژه شمارنده‌ای در یک دیکشنری نگه دار.",
                },
                "hard": {
                    "title": "کوتاه‌ترین مسیر در گراف",
                    "description": f"تابعی در {lang} بنویس که با پیمایش BFS کوتاه‌ترین مسیر بین دو گره در گراف بدون‌وزن را برگرداند و نبود مسیر را مدیریت کند.",
                    "hint": "صف را همراه با والد هر گره نگه دار تا پس از رسیدن به مقصد مسیر را بازسازی کنی.",
                },
            }
            challenge = challenges.get(difficulty)
            if challenge is None:
                raise ValueError("MockProvider requires an explicit Easy, Medium, or Hard difficulty.")
            return json.dumps({**challenge, "difficulty": difficulty}, ensure_ascii=False)
        goal = profile.get("goal", "general")
        return f"Practice small projects in {lang}. Focus on real {goal} tasks. Improve tests."

class ProviderManager:
    def __init__(self, provider_names: Optional[List[str]] = None):
        order = provider_names or _get_setting("AI_PROVIDER_ORDER", ["gemini"])
        if isinstance(order, str):
            order = [o.strip() for o in order.split(",") if o.strip()]
        mapping = {
            "gemini": GeminiProvider,
            "mock": MockProvider,
        }
        self.providers = []
        for name in order:
            cls = mapping.get(name)
            if cls:
                self.providers.append(cls())
        ai_strict = str(_get_setting("AI_STRICT", "0")).strip() == "1"
        if not ai_strict and not any(isinstance(p, MockProvider) for p in self.providers):
            self.providers.append(MockProvider())

        self.retry_max = int(_get_setting("AI_RETRY_MAX", 2))
        self.request_timeout = int(_get_setting("AI_REQUEST_TIMEOUT", 12))

    async def generate_with_fallback(self, prompt: str, *, telegram_id: int | None = None) -> str:
        if telegram_id is not None:
            from bot.services.ai_rate_limit_service import (
                AI_RATE_LIMIT_MESSAGE,
                AI_RATE_LIMIT_UNAVAILABLE_MESSAGE,
                allow_ai_request,
            )

            allowed = await allow_ai_request(telegram_id)
            if allowed is False:
                return AI_RATE_LIMIT_MESSAGE
            if allowed is None:
                return AI_RATE_LIMIT_UNAVAILABLE_MESSAGE

        last_exc = None
        for provider in self.providers:
            name = provider.__class__.__name__
            for attempt in range(self.retry_max + 1):
                try:
                    start = time.time()
                    text = await provider.generate(prompt, timeout=self.request_timeout)
                    elapsed = time.time() - start
                    logger.info("AI success provider=%s attempt=%d elapsed=%.2f", name, attempt, elapsed)
                    return text
                except asyncio.TimeoutError:
                    logger.warning("Timeout on provider=%s attempt=%d", name, attempt)
                    last_exc = asyncio.TimeoutError()
                except Exception as exc:
                    logger.exception("Provider %s attempt %d failed: %s", name, attempt, exc)
                    last_exc = exc
                backoff = 0.5 * (2 ** attempt)
                await asyncio.sleep(backoff)
            logger.info("Provider %s failed after %d attempts, trying next provider", name, self.retry_max + 1)
        logger.error("All AI providers failed: %s", last_exc)
        return "متأسفانه در حال حاضر نمیتوانم توصیه‌ای تولید کنم. بعداً دوباره تلاش کن."

    async def test_providers(self, prompt: str = "test") -> list[dict]:
        """Run a short test against each provider and return status dicts.

        Each dict: {name, ok(bool), error(str|None), elapsed(float|None)}
        """
        results = []
        for provider in self.providers:
            name = provider.__class__.__name__
            start = None
            try:
                start = time.time()
                text = await provider.generate(prompt, timeout=self.request_timeout)
                elapsed = time.time() - start if start else None
                results.append({"name": name, "ok": True, "error": None, "elapsed": elapsed, "output_head": (text or "")[:400]})
            except Exception as exc:
                elapsed = time.time() - start if start else None
                results.append({"name": name, "ok": False, "error": str(exc), "elapsed": elapsed, "output_head": None})
        return results
