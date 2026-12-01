"""In-memory sliding-window rate limiter."""

import threading
from collections import deque


class SlidingWindowLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by string."""

    def __init__(self, limit: int, window_seconds: float) -> None:
        """Initialize limiter with max hits allowed per sliding window."""
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, now: float) -> float | None:
        """Record a hit for key at timestamp now, or return seconds until next allowed hit."""
        if self.limit <= 0:
            return max(self.window_seconds, 1.0)

        cutoff = now - self.window_seconds
        with self._lock:
            for existing_key, existing_dq in list(self._hits.items()):
                if not existing_dq or existing_dq[-1] <= cutoff:
                    del self._hits[existing_key]
                elif existing_key == key:
                    while existing_dq and existing_dq[0] <= cutoff:
                        existing_dq.popleft()
                    if not existing_dq:
                        del self._hits[existing_key]

            bucket = self._hits.get(key)
            if bucket is not None and len(bucket) >= self.limit:
                retry_after = (bucket[0] + self.window_seconds) - now
                return max(0.0, retry_after)

            if bucket is None:
                bucket = deque()
                self._hits[key] = bucket
            bucket.append(now)
            return None
