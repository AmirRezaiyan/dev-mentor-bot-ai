import unittest
from unittest.mock import AsyncMock, patch

from aiogram.fsm.storage.base import DefaultKeyBuilder
from aiogram.fsm.storage.memory import MemoryStorage

from bot.fsm_storage import build_fsm_storage, check_fsm_storage_connection


class FsmStorageTests(unittest.IsolatedAsyncioTestCase):
    def test_local_debug_mode_uses_memory_storage_when_redis_is_not_configured(self):
        storage = build_fsm_storage("", 3600, debug=True)
        self.assertIsInstance(storage, MemoryStorage)

    def test_production_mode_requires_redis(self):
        with self.assertRaisesRegex(RuntimeError, "REDIS_URL"):
            build_fsm_storage("", 3600, debug=False)

    def test_invalid_redis_url_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "redis://"):
            build_fsm_storage("http://redis.internal", 3600, debug=False)

    def test_invalid_ttl_is_rejected(self):
        for ttl in (0, -1, True):
            with self.subTest(ttl=ttl), self.assertRaisesRegex(ValueError, "FSM_STATE_TTL_SECONDS"):
                build_fsm_storage("redis://localhost:6379/0", ttl, debug=False)

    def test_redis_storage_receives_ttls_and_bot_aware_keys(self):
        from aiogram.fsm.storage.redis import RedisStorage

        expected_storage = object()
        with patch.object(RedisStorage, "from_url", return_value=expected_storage) as from_url:
            storage = build_fsm_storage("redis://localhost:6379/0", 7200, debug=False)

        self.assertIs(storage, expected_storage)
        from_url.assert_called_once()
        args, kwargs = from_url.call_args
        self.assertEqual(args, ("redis://localhost:6379/0",))
        self.assertEqual(kwargs["state_ttl"], 7200)
        self.assertEqual(kwargs["data_ttl"], 7200)
        self.assertIsInstance(kwargs["key_builder"], DefaultKeyBuilder)
        self.assertTrue(kwargs["key_builder"].with_bot_id)

    async def test_connection_check_pings_redis_client(self):
        storage = type("FakeRedisStorage", (), {})()
        storage.redis = type("FakeRedis", (), {"ping": AsyncMock(return_value=True)})()

        await check_fsm_storage_connection(storage)

        storage.redis.ping.assert_awaited_once()

    async def test_connection_check_is_noop_for_memory_storage(self):
        storage = MemoryStorage()
        await check_fsm_storage_connection(storage)
        await storage.close()

    async def test_connection_failure_is_propagated_for_startup_fail_fast(self):
        storage = type("FakeRedisStorage", (), {})()
        storage.redis = type("FakeRedis", (), {"ping": AsyncMock(side_effect=ConnectionError("offline"))})()

        with self.assertRaisesRegex(ConnectionError, "offline"):
            await check_fsm_storage_connection(storage)


if __name__ == "__main__":
    unittest.main()
