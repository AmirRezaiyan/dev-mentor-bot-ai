import os
import unittest
from uuid import uuid4

from aiogram.fsm.storage.base import DefaultKeyBuilder, StorageKey
from aiogram.fsm.storage.redis import RedisStorage


@unittest.skipUnless(os.getenv("TEST_REDIS_URL"), "TEST_REDIS_URL is not configured.")
class RedisFsmStorageIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_state_and_data_survive_storage_recreation(self):
        redis_url = os.environ["TEST_REDIS_URL"]
        key_builder = DefaultKeyBuilder(
            prefix=f"ci-fsm-{uuid4().hex}",
            with_bot_id=True,
        )
        key = StorageKey(bot_id=101, chat_id=202, user_id=303)

        first_storage = RedisStorage.from_url(
            redis_url,
            key_builder=key_builder,
            state_ttl=60,
            data_ttl=60,
        )
        await first_storage.set_state(key, "Onboarding:language")
        await first_storage.set_data(key, {"step": "language", "attempts": 2})
        await first_storage.close()

        # A new storage/client instance must read the state written by the old instance.
        second_storage = RedisStorage.from_url(
            redis_url,
            key_builder=key_builder,
            state_ttl=60,
            data_ttl=60,
        )
        try:
            self.assertEqual(await second_storage.get_state(key), "Onboarding:language")
            self.assertEqual(
                await second_storage.get_data(key),
                {"step": "language", "attempts": 2},
            )

            state_ttl = await second_storage.redis.ttl(key_builder.build(key, "state"))
            data_ttl = await second_storage.redis.ttl(key_builder.build(key, "data"))
            self.assertGreater(state_ttl, 0)
            self.assertGreater(data_ttl, 0)
        finally:
            await second_storage.close()


if __name__ == "__main__":
    unittest.main()
