"""Safe cleanup for an in-progress submission when its FSM flow is replaced."""

import logging
from datetime import date

from asgiref.sync import sync_to_async
from django.utils import timezone

from bot.models import BotUser
from bot.services.challenge_service import release_submission_claim
from bot.states import ChallengeSubmission

logger = logging.getLogger(__name__)


async def clear_active_submission_state(state, telegram_user_id: int | None) -> bool:
    """Release a pending submission claim before replacing its FSM state.

    Returns False without touching unrelated FSM flows. The original submission
    date is kept in FSM data so a command around local midnight releases the
    correct day's claim.
    """
    if await state.get_state() != ChallengeSubmission.awaiting_submission.state:
        return False

    data = await state.get_data()
    claim_token = data.get("claim_token")
    raw_submission_date = data.get("submission_date")
    try:
        submission_date = (
            date.fromisoformat(raw_submission_date)
            if isinstance(raw_submission_date, str)
            else timezone.localdate()
        )
    except ValueError:
        logger.warning("Invalid submission date in FSM data; using local date")
        submission_date = timezone.localdate()

    if claim_token and telegram_user_id is not None:
        try:
            def _release():
                user_id = (
                    BotUser.objects.filter(telegram_id=telegram_user_id)
                    .values_list("pk", flat=True)
                    .first()
                )
                if user_id is None:
                    return False
                release_submission_claim(user_id, submission_date, claim_token)
                return True

            released = await sync_to_async(_release)()
            if not released:
                logger.warning(
                    "Cannot release pending submission claim; BotUser not found for telegram_id=%s",
                    telegram_user_id,
                )
        except Exception:
            logger.exception(
                "Could not release pending submission claim for telegram_id=%s",
                telegram_user_id,
            )

    await state.clear()
    return True
