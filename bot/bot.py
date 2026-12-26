import logging

from aiogram import Bot, Dispatcher
from django.conf import settings
from bot.fsm_storage import build_fsm_storage, check_fsm_storage_connection
from bot.handlers.daily_challenge import router as challenge_router
from bot.handlers.challenge_done import router as challenge_done_router
from bot.handlers.my_attempts import router as my_attempts_router
from bot.handlers.submission import router as submission_router
from bot.handlers.code_review import router as code_review_router
from bot.utils.telegram_commands import set_bot_commands
from bot.handlers.menu import router as menu_router, fallback_router
from bot.handlers.github_explain import router as github_router
from bot.handlers.debug import router as debug_router
from bot.handlers.start import router as start_router
from bot.handlers.onboarding import router as onboarding_router
from bot.handlers.profile import router as profile_router
from bot.handlers.roadmap import router as roadmap_router
from bot.handlers.skill_progress import router as skill_progress_router
from bot.handlers.learning_analytics import router as learning_analytics_router
from bot.handlers.skill_assessment import router as skill_assessment_router
from bot.handlers.skill_review import router as skill_review_router
from bot.handlers.project_learning import router as project_learning_router
from bot.handlers.advice import router as advice_router
from bot.middlewares.error_handler import global_error_handler

logger = logging.getLogger(__name__)

bot = Bot(token=settings.BOT_TOKEN)
storage = build_fsm_storage(
    settings.REDIS_URL,
    settings.FSM_STATE_TTL_SECONDS,
    debug=settings.DEBUG,
)
dp = Dispatcher(storage=storage)

dp.include_router(start_router)
dp.include_router(onboarding_router)
dp.include_router(profile_router)
dp.include_router(roadmap_router)
dp.include_router(skill_progress_router)
dp.include_router(learning_analytics_router)
dp.include_router(skill_assessment_router)
dp.include_router(skill_review_router)
dp.include_router(project_learning_router)
dp.include_router(advice_router)
dp.include_router(challenge_router)
dp.include_router(challenge_done_router)
dp.include_router(my_attempts_router)
dp.include_router(submission_router)
dp.include_router(code_review_router)
dp.include_router(github_router)
dp.include_router(menu_router)
dp.include_router(debug_router)
dp.include_router(fallback_router)
dp.errors.register(global_error_handler)

async def start_bot():
    try:
        await check_fsm_storage_connection(storage)
    except Exception as exc:
        logger.exception("FSM storage is unavailable; refusing to start polling")
        await storage.close()
        raise RuntimeError("FSM storage connection failed; check REDIS_URL and Redis availability.") from exc

    try:
        await set_bot_commands(bot)
    except Exception:
        logger.exception("Could not synchronize Telegram bot commands; continuing to poll")

    try:
        await dp.start_polling(bot)
    finally:
        await storage.close()
        await bot.session.close()
