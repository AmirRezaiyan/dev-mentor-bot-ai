import importlib
import os
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from tests import support
import config.settings as project_settings


@contextmanager
def configured_environment(values):
    with patch.dict(os.environ, values, clear=True):
        try:
            yield importlib.reload(project_settings)
        finally:
            pass
    importlib.reload(project_settings)


class SettingsTests(unittest.TestCase):
    def test_missing_secret_key_in_production_raises_clear_error(self):
        with self.assertRaisesRegex(RuntimeError, "SECRET_KEY"):
            with configured_environment({"DEBUG": "false"}):
                pass

    def test_missing_secret_key_in_development_uses_development_only_key(self):
        with configured_environment({"DEBUG": "true"}) as settings_module:
            self.assertEqual(settings_module.SECRET_KEY, "development-only-insecure-secret-key")

    def test_debug_environment_boolean_spellings(self):
        cases = {"true": True, "1": True, "false": False, "0": False}
        for value, expected in cases.items():
            with self.subTest(value=value), configured_environment({"DEBUG": value, "SECRET_KEY": "test-key"}) as settings_module:
                self.assertEqual(settings_module.DEBUG, expected)

    def test_invalid_debug_boolean_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "DEBUG"):
            with configured_environment({"DEBUG": "sometimes", "SECRET_KEY": "test-key"}):
                pass

    def test_allowed_hosts_are_read_and_trimmed_from_environment(self):
        with configured_environment({"DEBUG": "false", "SECRET_KEY": "test-key", "ALLOWED_HOSTS": "app.example, localhost ,,"}) as settings_module:
            self.assertEqual(settings_module.ALLOWED_HOSTS, ["app.example", "localhost"])

    def test_debug_ids_are_parsed_from_environment_not_a_fixed_code_value(self):
        with configured_environment({"DEBUG": "true", "DEBUG_ALLOWED_IDS": "11, 22, bad"}) as settings_module:
            self.assertEqual(settings_module.DEBUG_ALLOWED_IDS, [11, 22])

    def test_rate_limit_values_must_be_valid(self):
        with configured_environment({"DEBUG": "true"}) as settings_module:
            self.assertGreater(settings_module.AI_RATE_LIMIT_PER_MINUTE, 0)
            self.assertGreater(settings_module.AI_REQUEST_TIMEOUT, 0)
            self.assertGreaterEqual(settings_module.AI_RETRY_MAX, 0)
            self.assertGreater(settings_module.GITHUB_EXPLAIN_COOLDOWN_SECONDS, 0)
            self.assertGreater(settings_module.SUBMISSION_CLAIM_TIMEOUT_SECONDS, 0)
            self.assertEqual(settings_module.FSM_STATE_TTL_SECONDS, 604800)
            self.assertEqual(settings_module.REDIS_URL, "")
            self.assertEqual(settings_module.ADAPTIVE_DIFFICULTY_WINDOW, 5)
            self.assertEqual(settings_module.ADAPTIVE_DIFFICULTY_MIN_EVALUATIONS, 3)
            self.assertEqual(settings_module.ADAPTIVE_DIFFICULTY_INCREASE_THRESHOLD, 0.8)

    def test_invalid_rate_limit_environment_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "AI_RATE_LIMIT_PER_MINUTE"):
            with configured_environment({"DEBUG": "true", "AI_RATE_LIMIT_PER_MINUTE": "-1"}):
                importlib.reload(project_settings)

    def test_invalid_fsm_state_ttl_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "FSM_STATE_TTL_SECONDS"):
            with configured_environment({"DEBUG": "true", "FSM_STATE_TTL_SECONDS": "0"}):
                pass

    def test_redis_url_is_trimmed(self):
        with configured_environment({
            "DEBUG": "true",
            "REDIS_URL": " redis://localhost:6379/0 ",
        }) as settings_module:
            self.assertEqual(settings_module.REDIS_URL, "redis://localhost:6379/0")

    def test_invalid_claim_timeout_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "SUBMISSION_CLAIM_TIMEOUT_SECONDS"):
            with configured_environment({"DEBUG": "true", "SUBMISSION_CLAIM_TIMEOUT_SECONDS": "0"}):
                pass

    def test_adaptive_evaluation_window_cannot_be_smaller_than_minimum(self):
        with self.assertRaisesRegex(ValueError, "cannot exceed"):
            with configured_environment({
                "DEBUG": "true",
                "ADAPTIVE_DIFFICULTY_WINDOW": "2",
                "ADAPTIVE_DIFFICULTY_MIN_EVALUATIONS": "3",
            }):
                pass

    def test_adaptive_thresholds_must_be_ordered(self):
        with self.assertRaisesRegex(ValueError, "lower than"):
            with configured_environment({
                "DEBUG": "true",
                "ADAPTIVE_DIFFICULTY_INCREASE_THRESHOLD": "0.5",
                "ADAPTIVE_DIFFICULTY_DECREASE_THRESHOLD": "0.5",
            }):
                pass


if __name__ == "__main__":
    unittest.main()
