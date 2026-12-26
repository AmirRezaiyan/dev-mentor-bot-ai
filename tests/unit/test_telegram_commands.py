import unittest
from unittest.mock import AsyncMock

from tests import support
from bot.utils.telegram_commands import set_bot_commands


class TelegramCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_phase_one_commands_are_visible_in_telegram_command_menu(self):
        bot = type("FakeBot", (), {})()
        bot.set_my_commands = AsyncMock()
        await set_bot_commands(bot)
        bot.set_my_commands.assert_awaited_once()
        names = {command.command for command in bot.set_my_commands.await_args.args[0]}
        self.assertTrue({"review", "assess", "review_skills", "skills", "projects", "project", "analytics", "cancel"}.issubset(names))


if __name__ == "__main__":
    unittest.main()
