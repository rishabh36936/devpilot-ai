"""Small in-process sliding-window rate limiter (single-instance free-tier deployment).

For multi-instance deployments swap for Redis; interface is intentionally tiny.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit: int, window_s: float = 60.0) -> None:
        self.limit, self.window_s = limit, window_s
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > self.window_s:
            q.popleft()
        if len(q) >= self.limit:
            return False, max(1, int(self.window_s - (now - q[0])))
        q.append(now)
        if len(self._hits) > 20000:  # bound memory
            for k in [k for k, v in self._hits.items() if not v][:5000]:
                self._hits.pop(k, None)
        return True, 0
