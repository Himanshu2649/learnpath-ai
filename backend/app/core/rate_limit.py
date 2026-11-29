"""Per-user limit on costly operations (AI generation, transcript fetching). PRD §15: "Apply
sensible request limits to costly transcript and AI-generation operations."

A sliding window kept in memory: each user may make `AI_RATE_LIMIT_PER_MINUTE` calls in any
60-second window. Limits are per server process; Phase 8's optional Redis can share them
between processes.
"""

import math
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import Depends

from app.core.config import get_settings
from app.core.deps import CurrentUser
from app.core.errors import TooManyRequests
from app.models import User

WINDOW_SECONDS = 60.0


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._calls: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, now: float | None = None) -> float:
        """Record a call. Returns 0 if allowed, else seconds until the next one is allowed."""
        now = time.monotonic() if now is None else now
        calls = self._calls[key]
        while calls and calls[0] <= now - WINDOW_SECONDS:
            calls.popleft()
        if len(calls) >= limit:
            return calls[0] + WINDOW_SECONDS - now
        calls.append(now)
        return 0.0

    def reset(self) -> None:
        self._calls.clear()


limiter = SlidingWindowLimiter()


async def generation_limit(user: CurrentUser) -> User:
    """Dependency for generation endpoints: 429 once the user is over the limit."""
    wait = limiter.hit(f"generate:{user.id}", get_settings().ai_rate_limit_per_minute)
    if wait:
        raise TooManyRequests("Too many generation requests. Try again shortly.",
                              details={"retry_after_seconds": math.ceil(wait)})
    return user


GenerationUser = Annotated[User, Depends(generation_limit)]
