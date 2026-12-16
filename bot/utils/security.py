"""Dependency-free helpers for input validation."""
from __future__ import annotations
import re
import threading
import time
from urllib.parse import urlsplit

ALLOWED_SUBMISSION_EXTENSIONS = frozenset({
    ".c", ".cpp", ".cs", ".css", ".go", ".html", ".java", ".js", ".json",
    ".kt", ".md", ".php", ".py", ".rb", ".rs", ".sh", ".sql", ".swift",
    ".ts", ".txt",
})


def parse_integer_ids(value: str) -> list[int]:
    identifiers = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            identifiers.append(int(item))
        except ValueError:
            continue
    return identifiers


def is_debug_user_allowed(user_id: int | None, allowed_ids: list[int]) -> bool:
    return user_id is not None and user_id in allowed_ids


def is_payload_too_large(reported_size: int | None, actual_size: int | None, limit: int = 200_000) -> bool:
    return any(size is not None and size > limit for size in (reported_size, actual_size))


def parse_github_repo_url(url: str) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or parsed.hostname != "github.com":
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        return None
    owner, repository = parts[0], parts[1]
    if repository.endswith(".git"):
        repository = repository[:-4]
    valid = re.compile(r"^[A-Za-z0-9_.-]+$")
    if not valid.fullmatch(owner) or not valid.fullmatch(repository):
        return None
    if owner in {".", ".."} or repository in {".", ".."}:
        return None
    return owner, repository


class UserRateLimiter:
    """Process-local per-user cooldown limiter."""

    def __init__(self, cooldown_seconds: float, clock=time.monotonic):
        self.cooldown_seconds = max(0.0, float(cooldown_seconds))
        self._clock = clock
        self._last_request: dict[int, float] = {}
        self._lock = threading.Lock()
        self._last_cleanup = self._clock()
        # Sweep at least once every five minutes (or once a cooldown, if shorter).
        self._cleanup_interval = min(max(self.cooldown_seconds, 60.0), 300.0)

    def allow(self, user_id: int) -> bool:
        now = self._clock()
        with self._lock:
            if now - self._last_cleanup >= self._cleanup_interval:
                cutoff = now - self.cooldown_seconds
                self._last_request = {
                    cached_user_id: timestamp
                    for cached_user_id, timestamp in self._last_request.items()
                    if timestamp > cutoff
                }
                self._last_cleanup = now

            previous = self._last_request.get(user_id)
            if previous is not None and now - previous < self.cooldown_seconds:
                return False
            self._last_request[user_id] = now
            return True
