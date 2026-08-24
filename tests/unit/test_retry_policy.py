from __future__ import annotations

import pytest

from app.ai.retry_policy import RetryPolicy, is_retryable


def test_retryable_timeout():
    assert is_retryable(TimeoutError("timeout")) is True


def test_retryable_429():
    assert is_retryable(RuntimeError("HTTP 429 rate limit")) is True


def test_non_retryable_401():
    assert is_retryable(RuntimeError("401 unauthenticated")) is False


def test_non_retryable_invalid_request():
    assert is_retryable(ValueError("invalid_request: bad field")) is False


@pytest.mark.asyncio
async def test_retry_policy_succeeds_after_failure():
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise TimeoutError("temporarily unavailable")
        return "ok"

    policy = RetryPolicy(max_attempts=3, base_delay=0.01, jitter=0)
    result = await policy.run(flaky)
    assert result == "ok"
    assert attempts["n"] == 2


@pytest.mark.asyncio
async def test_retry_policy_skips_non_retryable():
    def bad():
        raise RuntimeError("401 unauthorized api key")

    policy = RetryPolicy(max_attempts=5, base_delay=0.01, jitter=0)
    with pytest.raises(RuntimeError, match="401"):
        await policy.run(bad)
