import importlib
import unittest
from unittest.mock import patch

from tests import support


class DispatcherWiringTests(unittest.TestCase):
    def test_fallback_is_last_and_global_error_observer_is_registered(self):
        with patch("aiogram.Bot"):
            app = importlib.import_module("bot.bot")

        self.assertIs(app.dp.sub_routers[-1], app.fallback_router)
        self.assertIn(app.code_review_router, app.dp.sub_routers)
        self.assertIn(app.skill_assessment_router, app.dp.sub_routers)
        self.assertIn(app.skill_review_router, app.dp.sub_routers)
        self.assertIn(app.project_learning_router, app.dp.sub_routers)
        self.assertLess(
            app.dp.sub_routers.index(app.github_router),
            app.dp.sub_routers.index(app.menu_router),
        )
        callbacks = [handler.callback for handler in app.dp.errors.handlers]
        self.assertIn(app.global_error_handler, callbacks)
        from aiogram.fsm.storage.memory import MemoryStorage
        self.assertIsInstance(app.storage, MemoryStorage)
