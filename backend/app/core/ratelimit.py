"""Sliding-window rate limiter, kept in process memory.

Each API process counts on its own. Account lockout is stored in the database,
so brute-force protection still holds when several processes run.
"""

import threading
import time
from collections import deque

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import TooManyRequests


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._next_sweep = 0.0

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if now > self._next_sweep:
                self._sweep(now)
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                retry = int(hits[0] + self.window - now) + 1
                raise TooManyRequests(
                    f"Too many attempts. Try again in {retry} seconds.",
                    headers={"Retry-After": str(retry)},
                )
            hits.append(now)

    def _sweep(self, now: float) -> None:
        """Drop idle keys so memory cannot grow without bound."""
        self._next_sweep = now + self.window
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
            del self._hits[key]

    def __call__(self, request: Request) -> None:
        if get_settings().environment != "test":
            self.hit(request.client.host if request.client else "unknown")


login_limiter = RateLimiter(limit=20, window_seconds=60)
register_limiter = RateLimiter(limit=5, window_seconds=600)
upload_limiter = RateLimiter(limit=20, window_seconds=600)
