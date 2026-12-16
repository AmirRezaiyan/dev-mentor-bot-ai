import unittest

from bot.utils.security import (
    is_debug_user_allowed,
    is_payload_too_large,
    parse_github_repo_url,
    UserRateLimiter,
    parse_integer_ids,
)


class SecurityHelpersTests(unittest.TestCase):
    def test_parse_integer_ids_ignores_empty_and_invalid_values(self):
        self.assertEqual(parse_integer_ids("12, 34,invalid,, -5"), [12, 34, -5])

    def test_debug_allowlist_requires_an_exact_user_id(self):
        self.assertTrue(is_debug_user_allowed(42, [42, 99]))
        self.assertFalse(is_debug_user_allowed(43, [42, 99]))
        self.assertFalse(is_debug_user_allowed(None, [42]))

    def test_upload_size_checks_reported_and_actual_size(self):
        self.assertFalse(is_payload_too_large(100, 150))
        self.assertTrue(is_payload_too_large(200_001, None))
        self.assertTrue(is_payload_too_large(None, 200_001))
        self.assertFalse(is_payload_too_large(None, None))

    def test_github_repository_url_parser(self):
        self.assertEqual(parse_github_repo_url("https://github.com/example/project.git"), ("example", "project"))
        self.assertEqual(parse_github_repo_url("https://github.com/example/project/tree/main"), ("example", "project"))
        self.assertIsNone(parse_github_repo_url("https://evil.example/example/project"))
        self.assertIsNone(parse_github_repo_url("https://github.com/example"))
        self.assertIsNone(parse_github_repo_url("javascript://github.com/example/project"))

    def test_user_rate_limiter_prunes_expired_user_entries(self):
        now = [100.0]
        limiter = UserRateLimiter(30, clock=lambda: now[0])
        self.assertTrue(limiter.allow(1))
        self.assertTrue(limiter.allow(2))
        self.assertEqual(len(limiter._last_request), 2)

        now[0] += 61
        self.assertTrue(limiter.allow(3))
        self.assertEqual(limiter._last_request, {3: 161.0})

    def test_user_rate_limiter_enforces_cooldown_per_user(self):
        now = [100.0]
        limiter = UserRateLimiter(30, clock=lambda: now[0])
        self.assertTrue(limiter.allow(1))
        self.assertFalse(limiter.allow(1))
        self.assertTrue(limiter.allow(2))
        now[0] += 30
        self.assertTrue(limiter.allow(1))


if __name__ == "__main__":
    unittest.main()
