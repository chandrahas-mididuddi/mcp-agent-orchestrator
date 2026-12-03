"""Retry tests: transient failures retried, permanent ones not."""

import pytest

from mcp_orchestrator.retry import RetryPolicy, call_with_retry
from mcp_orchestrator.tools import ToolError, TransientError


def test_succeeds_after_transient_failures(fast_retry):
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise TransientError("boom")
        return "done"

    result, used = call_with_retry(flaky, fast_retry)
    assert result == "done"
    assert used == 3


def test_gives_up_after_max_attempts(fast_retry):
    def always_fails():
        raise TransientError("always down")

    with pytest.raises(TransientError, match="always down"):
        call_with_retry(always_fails, fast_retry)


def test_permanent_error_is_not_retried(fast_retry):
    calls = {"n": 0}

    def permanent():
        calls["n"] += 1
        raise ToolError("bad input")

    with pytest.raises(ToolError):
        call_with_retry(permanent, fast_retry)
    assert calls["n"] == 1


def test_backoff_delay_grows_and_caps():
    policy = RetryPolicy(max_attempts=5, base_delay_seconds=1.0,
                         backoff_factor=2.0, max_delay_seconds=3.0, jitter=False)
    assert policy.delay_for(1) == 1.0
    assert policy.delay_for(2) == 2.0
    assert policy.delay_for(3) == 3.0  # capped at max_delay_seconds
    assert policy.delay_for(4) == 3.0
