"""Create an FSM backend suitable for local development or durable deployments."""

import logging

from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage

logger = logging.getLogger(__name__)


def build_fsm_storage(
    redis_url: str | None,
    state_ttl_seconds: int,
    *,
    debug: bool,
) -> BaseStorage:
    if isinstance(state_ttl_seconds, bool) or not isinstance(state_ttl_seconds, int) or state_ttl_seconds < 1:
        raise ValueError("FSM_STATE_TTL_SECONDS must be a positive integer.")

    normalized_url = (redis_url or "").strip()
    if normalized_url:
        if not normalized_url.startswith(("redis://", "rediss://", "unix://")):
            raise ValueError("REDIS_URL must use redis://, rediss://, or unix://.")

        from aiogram.fsm.storage.base import DefaultKeyBuilder
        from aiogram.fsm.storage.redis import RedisStorage

        return RedisStorage.from_url(
            normalized_url,
            key_builder=DefaultKeyBuilder(with_bot_id=True),
            state_ttl=state_ttl_seconds,
            data_ttl=state_ttl_seconds,
        )

    if debug:
        logger.warning(
            "REDIS_URL is not configured; FSM uses MemoryStorage and active conversations "
            "will be lost if the bot process restarts. Configure Redis for durable state."
        )
        return MemoryStorage()

    raise RuntimeError(
        "REDIS_URL must be configured when DEBUG is disabled. "
        "MemoryStorage is only supported for local development."
    )


async def check_fsm_storage_connection(storage: BaseStorage) -> None:
    """Fail during startup rather than poll with an unavailable Redis backend."""
    redis_client = getattr(storage, "redis", None)
    if redis_client is not None:
        await redis_client.ping()
