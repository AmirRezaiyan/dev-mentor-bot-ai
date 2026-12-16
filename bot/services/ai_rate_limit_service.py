"""Shared, database-backed AI request limiting for all user-facing AI features."""

import logging
from datetime import timedelta

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db.models import F
from django.utils import timezone

from bot.models import AIRequestBucket

logger = logging.getLogger(__name__)


def consume_ai_request_sync(telegram_id: int, *, now=None, limit: int | None = None) -> bool:
    """Atomically consume one request from the user's current fixed 60-second window."""
    if isinstance(telegram_id, bool) or not isinstance(telegram_id, int):
        return False

    now = now or timezone.now()
    limit = settings.AI_RATE_LIMIT_PER_MINUTE if limit is None else limit
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("AI request limit must be a positive integer.")

    window_start = now.replace(second=0, microsecond=0)
    bucket, created = AIRequestBucket.objects.get_or_create(
        telegram_id=telegram_id,
        window_start=window_start,
        defaults={"request_count": 0},
    )
    # Prune only when a user enters a new minute window, and only for that user.
    # This avoids a table-wide DELETE on every AI call (important for SQLite writers).
    if created:
        AIRequestBucket.objects.filter(
            telegram_id=telegram_id,
            window_start__lt=window_start - timedelta(minutes=5),
        ).delete()

    # The conditional F() update makes the cap atomic across separate workers/processes.
    updated = AIRequestBucket.objects.filter(
        pk=bucket.pk,
        request_count__lt=limit,
    ).update(request_count=F("request_count") + 1)
    return updated == 1


async def allow_ai_request(telegram_id: int) -> bool | None:
    """True means allowed, False means limited, None means the limiter database failed."""
    try:
        return await sync_to_async(consume_ai_request_sync, thread_sensitive=True)(telegram_id)
    except Exception:
        logger.exception("AI request limiter is unavailable for telegram_id=%s", telegram_id)
        return None


AI_RATE_LIMIT_MESSAGE = (
    "⚠️ محدودیت درخواست‌های هوش مصنوعی برای شما پر شده است. "
    "سهمیهٔ درخواست‌ها در ابتدای دقیقهٔ بعد دوباره شارژ می‌شود."
)
AI_RATE_LIMIT_UNAVAILABLE_MESSAGE = (
    "⚠️ در حال حاضر امکان بررسی محدودیت درخواست‌های هوش مصنوعی وجود ندارد. "
    "برای جلوگیری از درخواست‌های تکراری، کمی بعد دوباره تلاش کن."
)
