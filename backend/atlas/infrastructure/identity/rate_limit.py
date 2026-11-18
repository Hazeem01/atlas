"""In-process rate limiter (no Redis in v0.1).

Tech Spec §22 requires rate limits on auth. Stage 11 also limits instrument
search and research generation. Distributed / multi-replica limiting remains
a security follow-up when API replicas share state.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict


class InMemoryRateLimiter:
    """Sliding-window counter keyed by an opaque string (e.g. client IP + route)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str, *, limit: int, window_seconds: int) -> bool:
        """Return True if the request is within the limit; otherwise False."""
        now = time.monotonic()
        window_start = now - window_seconds
        with self._lock:
            recent = [t for t in self._hits[key] if t >= window_start]
            if len(recent) >= limit:
                self._hits[key] = recent
                return False
            recent.append(now)
            self._hits[key] = recent
            return True

    def reset(self) -> None:
        """Clear all counters (tests)."""
        with self._lock:
            self._hits.clear()


# Process-wide limiters — keys are action-prefixed; sharing one instance is fine.
auth_rate_limiter = InMemoryRateLimiter()
api_rate_limiter = InMemoryRateLimiter()


def reset_all_rate_limiters() -> None:
    """Clear all in-process limiters (tests)."""
    auth_rate_limiter.reset()
    api_rate_limiter.reset()
