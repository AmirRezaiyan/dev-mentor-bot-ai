"""Safe cleanup for an in-progress submission when its FSM flow is replaced."""

import logging
from datetime import date

from asgiref.sync import sync_to_async
from django.utils import timezone

from bot.models import BotUser, SubmissionClaim
from bot.services.challenge_service import release_submission_claim
from bot.states import ChallengeSubmission

logger = logging.getLogger(__name__)


async def clear_active_submission_state(state, telegram_user_id: int | None) -> bool | None:
    """Release a pending submission claim before replacing its FSM state.

    Returns None for unrelated FSM flows, True after cleanup, or False when
    cleanup could not safely release a live claim. Callers must not replace
    the state when False is returned.
    """
    if state is None:
        return None
    if await state.get_state() != ChallengeSubmission.awaiting_submission.state:
        return None

    data = await state.get_data()
    claim_token = data.get("claim_token")
    raw_submission_date = data.get("submission_date")
    if raw_submission_date is None:
        submission_date = timezone.localdate()
    elif isinstance(raw_submission_date, str):
        try:
            submission_date = date.fromisoformat(raw_submission_date)
        except ValueError:
            logger.error("Invalid submission date in FSM data; preserving submission state")
            return False
    else:
        logger.error("Invalid submission date type in FSM data; preserving submission state")
        return False

    original_session_id = data.get("submission_session_id")
    original_challenge_key = data.get("challenge_key")

    if claim_token:
        if telegram_user_id is None:
            logger.error("Cannot release pending submission claim without Telegram user id")
            return False
        try:
            def _release():
                user_id = (
                    BotUser.objects.filter(telegram_id=telegram_user_id)
                    .values_list("pk", flat=True)
                    .first()
                )
                if user_id is None:
                    return False
                if raw_submission_date is None:
                    # Older FSM sessions did not persist the claim date. The
                    # claim token is unique per user, so use it to locate the
                    # exact reservation even when midnight has passed.
                    SubmissionClaim.objects.filter(
                        user_id=user_id,
                        claim_token=claim_token,
                    ).delete()
                else:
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
                "Could not release pending submission claim for telegram_id=%s; preserving FSM state",
                telegram_user_id,
            )
            return False

    # The database release above is asynchronous. Another update may have
    # replaced this FSM state while it was in flight; never clear that newer
    # state as part of cleaning up the old submission.
    if await state.get_state() != ChallengeSubmission.awaiting_submission.state:
        return True
    current_data = await state.get_data()
    same_submission = (
        current_data.get("submission_session_id") == original_session_id
        and current_data.get("claim_token") == claim_token
        and current_data.get("submission_date") == raw_submission_date
        and current_data.get("challenge_key") == original_challenge_key
    )
    if not same_submission:
        return True

    await state.clear()
    return True



async def clear_submission_state_if_current(state, expected_session_id: str | None) -> bool:
    """Clear only the submission FSM session that started the current handler."""
    if state is None or await state.get_state() != ChallengeSubmission.awaiting_submission.state:
        return False
    data = await state.get_data()
    if data.get("submission_session_id") != expected_session_id:
        return False
    await state.clear()
    return True
