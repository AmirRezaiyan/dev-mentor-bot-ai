import textwrap

from bot.ai.providers import ProviderManager
from bot.models import BotUser

_provider_manager = ProviderManager()


def _build_prompt(user: BotUser) -> str:
    language = user.primary_language or "unknown"
    experience = user.experience_level or "unknown"
    goal = user.goal or "general"

    return textwrap.dedent(f"""
        You are a concise senior software mentor. Given the user profile below, produce ONE short, practical coding advice (max 4 lines). No emojis or markdown. Keep it actionable.

        Language: {language}
        Experience: {experience}
        Goal: {goal}

        Advice:
    """).strip()


async def generate_user_advice(user: BotUser) -> str:
    prompt = _build_prompt(user)
    return await _provider_manager.generate_with_fallback(
        prompt,
        telegram_id=user.telegram_id,
    )
