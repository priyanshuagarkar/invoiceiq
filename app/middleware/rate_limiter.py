"""
In-memory sliding-window rate limiter.

In production, swap the in-memory store for Redis/ElastiCache so the
limit is shared across ECS task replicas.

Two limiters are exposed:
  - default_rate_limit  : 60 requests / 60 seconds per user
  - upload_rate_limit   : 10 requests / 60 seconds per user
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from fastapi import Depends, HTTPException, Request, status

from app.core.dependencies import CurrentUserDep, UserContext


class _SlidingWindowLimiter:
    """Thread-safe sliding-window counter.  Not shared across processes."""

    def __init__(self, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window = window_seconds
        self._store: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def is_allowed(self, key: str) -> bool:
        now = time.time()
        cutoff = now - self._window
        with self._lock:
            timestamps = self._store[key]
            # Evict expired timestamps
            self._store[key] = [t for t in timestamps if t > cutoff]
            if len(self._store[key]) >= self._limit:
                return False
            self._store[key].append(now)
            return True

    def remaining(self, key: str) -> int:
        now = time.time()
        cutoff = now - self._window
        with self._lock:
            valid = [t for t in self._store.get(key, []) if t > cutoff]
            return max(0, self._limit - len(valid))


_default_limiter = _SlidingWindowLimiter(limit=60, window_seconds=60)
_upload_limiter = _SlidingWindowLimiter(limit=10, window_seconds=60)


def default_rate_limit(
    request: Request,
    user: CurrentUserDep,
) -> UserContext:
    """FastAPI dependency — enforces 60 req/min per user."""
    key = f"default:{user.user_id}"
    if not _default_limiter.is_allowed(key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Maximum 60 requests per minute.",
            headers={"Retry-After": "60"},
        )
    return user


def upload_rate_limit(
    request: Request,
    user: CurrentUserDep,
) -> UserContext:
    """FastAPI dependency — enforces 10 uploads/min per user."""
    key = f"upload:{user.user_id}"
    if not _upload_limiter.is_allowed(key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Upload rate limit exceeded. Maximum 10 uploads per minute.",
            headers={"Retry-After": "60"},
        )
    return user


# Annotated dependency aliases for injection into route signatures
from typing import Annotated

DefaultRateLimitDep = Annotated[UserContext, Depends(default_rate_limit)]
UploadRateLimitDep = Annotated[UserContext, Depends(upload_rate_limit)]
