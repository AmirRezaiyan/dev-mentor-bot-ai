import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from django.conf import settings
from bot.handlers.daily_challenge import router as challenge_router
from bot.handlers.challenge_done import router as challenge_done_router
from bot.handlers.my_attempts import router as my_attempts_router
from bot.handlers.submission import router as submission_router
from bot.utils.telegram_commands import set_bot_commands
from bot.handlers.menu import router as menu_router, fallback_router
from bot.handlers.github_explain import router as github_router
from bot.handlers.debug import router as debug_router
from bot.handlers.start import router as start_router
from bot.handlers.onboarding import router as onboarding_router
from bot.handlers.profile import router as profile_router
from bot.handlers.roadmap import router as roadmap_router
from bot.handlers.skill_progress import router as skill_progress_router
from bot.handlers.advice import router as advice_router
from bot.middlewares.error_handler import global_error_handler

bot = Bot(token=settings.BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

dp.include_router(start_router)
dp.include_router(onboarding_router)
dp.include_router(profile_router)
dp.include_router(roadmap_router)
dp.include_router(skill_progress_router)
dp.include_router(advice_router)
dp.include_router(challenge_router)
dp.include_router(challenge_done_router)
dp.include_router(my_attempts_router)
dp.include_router(submission_router)
dp.include_router(menu_router)
dp.include_router(github_router)
dp.include_router(debug_router)
dp.include_router(fallback_router)
dp.errors.register(global_error_handler)

logger = logging.getLogger(__name__)


async def start_bot():
    try:
        await set_bot_commands(bot)
    except Exception:
        logger.exception("Could not synchronize Telegram bot commands; continuing to poll")
    await dp.start_polling(bot)
