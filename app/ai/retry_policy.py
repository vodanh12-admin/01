"""
Retry policy with exponential backoff + jitter.

Classifies exceptions so client errors (4xx auth/validation) are not retried.
"""

from __future__ import annotations

import asyncio
import functools
import random
from collections.abc import Callable
from typing import Any

from app.core.constants import MAX_RETRIES, RETRY_BASE_DELAY
from app.core.logging_config import get_logger

logger = get_logger(__name__)

# Substrings / types that should NOT be retried
_NON_RETRYABLE_MARKERS = (
    "invalid argument",
    "invalid_request",
    "permission denied",
    "permission_denied",
    "unauthenticated",
    "api key",
    "api_key",
    "not found",
    "400",
    "401",
    "403",
    "404",
)


def is_retryable(exc: BaseException) -> bool:
    """Return True if the exception is worth retrying."""
    name = type(exc).__name__.lower()
    msg = str(exc).lower()

    # Explicit network / timeout style
    if any(k in name for k in ("timeout", "connection", "unavailable", "server")):
        return True
    if any(
        k in msg
        for k in ("timeout", "connection", "temporarily", "429", "500", "502", "503", "504")
    ):
        return True

    # Client / auth errors — do not retry
    if any(marker in msg for marker in _NON_RETRYABLE_MARKERS):
        return False
    # Client-side / validation style errors should not be retried
    non_retry_names = ("validation", "permission", "auth", "valueerror", "typeerror")
    return not any(k in name for k in non_retry_names)


class RetryPolicy:
    def __init__(
        self,
        max_attempts: int = MAX_RETRIES,
        base_delay: float = RETRY_BASE_DELAY,
        max_delay: float = 30.0,
        jitter: float = 0.5,
    ) -> None:
        self.max_attempts = max(1, max_attempts)
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.jitter = jitter

    def delay_for(self, attempt: int) -> float:
        """attempt is 0-based."""
        delay = self.base_delay * (2**attempt) + random.uniform(0, self.jitter)
        return min(delay, self.max_delay)

    async def run(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """
        Run a sync callable in the default executor with retries.
        """
        loop = asyncio.get_running_loop()
        bound = functools.partial(func, *args, **kwargs)
        last_exc: BaseException | None = None

        for attempt in range(self.max_attempts):
            try:
                return await loop.run_in_executor(None, bound)
            except Exception as exc:
                last_exc = exc
                if attempt >= self.max_attempts - 1 or not is_retryable(exc):
                    logger.warning(
                        "Call failed (attempt %s/%s, retryable=%s): %s",
                        attempt + 1,
                        self.max_attempts,
                        is_retryable(exc),
                        exc,
                    )
                    raise
                delay = self.delay_for(attempt)
                logger.info(
                    "Retrying after %.2fs (attempt %s/%s): %s",
                    delay,
                    attempt + 1,
                    self.max_attempts,
                    type(exc).__name__,
                )
                await asyncio.sleep(delay)

        assert last_exc is not None
        raise last_exc


# Default shared policy
default_retry_policy = RetryPolicy()
