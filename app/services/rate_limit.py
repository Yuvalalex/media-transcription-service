"""Sliding-window upload limit per client IP (ADR 0010)."""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimiter:
    # TRADE-OFF: in-process memory, keyed by the connection's peer IP. Production would keep the
    # window in Redis (shared across replicas) and read the client IP from a trusted proxy header.
    def __init__(
        self, limit: int, window: float = 60.0, monotonic: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window = window
        self._now = monotonic
        self._hits: defaultdict[str, deque[float]] = defaultdict(deque)

    def check(self, client: str) -> int | None:
        """Record a hit. Returns None if allowed, else the seconds until a slot frees up."""
        now = self._now()
        hits = self._hits[client]
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return max(1, math.ceil(hits[0] + self.window - now))
        hits.append(now)
        return None
