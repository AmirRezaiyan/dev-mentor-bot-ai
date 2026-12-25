import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from aiogram.types import ErrorEvent

from bot.middlewares.error_handler import global_error_handler


class GlobalErrorHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_message_exception_gets_safe_generic_response(self):
        message = SimpleNamespace(
            from_user=SimpleNamespace(id=42),
            answer=AsyncMock(),
        )
        update = SimpleNamespace(
            update_id=12,
            callback_query=None,
            message=message,
            edited_message=None,
        )
        event = ErrorEvent.model_construct(update=update, exception=RuntimeError("private code must not be sent"))

        handled = await global_error_handler(event)

        self.assertTrue(handled)
        message.answer.assert_awaited_once()
        self.assertIn("در انجام این کار مشکلی پیش آمد", message.answer.await_args.args[0])
        self.assertNotIn("private code", message.answer.await_args.args[0])

    async def test_callback_exception_is_acknowledged_with_safe_alert(self):
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=42),
            answer=AsyncMock(),
        )
        update = SimpleNamespace(
            update_id=13,
            callback_query=callback,
            message=None,
            edited_message=None,
        )
        event = ErrorEvent.model_construct(update=update, exception=RuntimeError("private details"))

        handled = await global_error_handler(event)

        self.assertTrue(handled)
        callback.answer.assert_awaited_once()
        self.assertTrue(callback.answer.await_args.kwargs["show_alert"])
        self.assertNotIn("private details", callback.answer.await_args.args[0])

    async def test_failed_callback_ack_falls_back_to_chat_message(self):
        chat_message = SimpleNamespace(answer=AsyncMock())
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=42),
            message=chat_message,
            answer=AsyncMock(side_effect=RuntimeError("query already answered")),
        )
        update = SimpleNamespace(
            update_id=14,
            callback_query=callback,
            message=None,
            edited_message=None,
        )
        event = ErrorEvent.model_construct(update=update, exception=RuntimeError("private details"))

        handled = await global_error_handler(event)

        self.assertTrue(handled)
        chat_message.answer.assert_awaited_once()
        self.assertIn("انجام این درخواست کامل نشد", chat_message.answer.await_args.args[0])
        self.assertNotIn("private details", chat_message.answer.await_args.args[0])


if __name__ == "__main__":
    unittest.main()
