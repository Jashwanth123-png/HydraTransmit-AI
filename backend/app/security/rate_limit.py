"""Sliding-window in-memory rate limiter for chat and auth endpoints.

Note: In-memory storage is scoped per worker process. For multi-instance horizontal scaling,
replace `_hits` with a shared Redis sorted-set backend.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Simple per-IP + bucket sliding-window rate limiter with stale-key pruning."""

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._last_prune: float = 0.0

    def reset(self) -> None:
        """Clear all counters (primarily for tests)."""
        self._hits.clear()
        self._last_prune = 0.0

    def _prune_stale(self, now: float, window_seconds: int) -> None:
        if now - self._last_prune < 300:
            return
        self._last_prune = now
        cutoff = now - window_seconds
        stale_keys = [k for k, dq in self._hits.items() if not dq or dq[-1] <= cutoff]
        for k in stale_keys:
            del self._hits[k]

    def check(self, key: str, bucket: str, max_requests: int, window_seconds: int = 60) -> None:
        """Raise HTTP 429 if request rate exceeds limit in sliding window."""
        now = time.monotonic()
        self._prune_stale(now, window_seconds)
        cutoff = now - window_seconds
        dq = self._hits[(bucket, key)]
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for {bucket}. Please wait a moment and try again.",
            )
        dq.append(now)


rate_limiter = SlidingWindowRateLimiter()


def client_ip(request: Request) -> str:
    """Extract client IP safely honoring X-Forwarded-For first hop when behind Render proxy."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
