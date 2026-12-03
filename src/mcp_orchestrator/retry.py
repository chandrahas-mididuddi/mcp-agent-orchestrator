"""Retry with exponential backoff.

Only :class:`~mcp_orchestrator.tools.TransientError` is retried —
permanent :class:`~mcp_orchestrator.tools.ToolError` failures surface
immediately. Delays are capped so a run cannot stall indefinitely.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Callable, TypeVar

from .tools import TransientError

T = TypeVar("T")


@dataclass
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.5
    backoff_factor: float = 2.0
    max_delay_seconds: float = 5.0
    jitter: bool = True

    def delay_for(self, attempt: int) -> float:
        """Delay before retry number ``attempt`` (1-based)."""
        delay = self.base_delay_seconds * (self.backoff_factor ** (attempt - 1))
        delay = min(delay, self.max_delay_seconds)
        if self.jitter:
            delay *= random.uniform(0.5, 1.0)
        return delay


def call_with_retry(fn: Callable[[], T], policy: RetryPolicy) -> tuple[T, int]:
    """Call ``fn`` until it succeeds or attempts run out.

    Returns ``(result, attempts_used)``. Raises the last
    :class:`TransientError` if every attempt fails.
    """
    last_error: TransientError | None = None
    for attempt in range(1, policy.max_attempts + 1):
        try:
            return fn(), attempt
        except TransientError as exc:
            last_error = exc
            if attempt == policy.max_attempts:
                break
            time.sleep(policy.delay_for(attempt))
    assert last_error is not None
    raise last_error
