"""Retry and fallback execution engine with exponential backoff."""

from __future__ import annotations

import logging
import time
from typing import Callable, TypeVar

from backend.resilience.logger import log_event

T = TypeVar("T")


class ResilienceEngine:
    """Execute primary operations with bounded exponential-backoff retries and fallback."""

    def __init__(self, sleep_fn: Callable[[float], None] = time.sleep) -> None:
        self._sleep_fn = sleep_fn

    def execute_with_fallback(
        self,
        primary_fn: Callable[[], T],
        fallback_fn: Callable[[], T],
        max_retries: int = 2,
        base_delay: float = 0.05,
        logger: logging.Logger | None = None,
        correlation_id: str = "",
    ) -> tuple[T, bool, int]:
        """Run primary_fn up to (1 + max_retries) times before falling back to fallback_fn.

        Returns (result, used_fallback, primary_attempts).
        """
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        if base_delay < 0:
            raise ValueError("base_delay must be non-negative")

        total_primary_attempts = 1 + max_retries
        last_error: Exception | None = None

        for attempt in range(1, total_primary_attempts + 1):
            try:
                result = primary_fn()
                return result, False, attempt
            except Exception as exc:
                last_error = exc
                will_retry = attempt < total_primary_attempts
                if logger is not None:
                    log_event(
                        logger,
                        "WARNING" if will_retry else "ERROR",
                        "primary_attempt_failed" if will_retry else "primary_exhausted_using_fallback",
                        correlation_id=correlation_id,
                        attempt=attempt,
                        max_attempts=total_primary_attempts,
                        error=str(exc),
                        error_type=type(exc).__name__,
                    )
                if will_retry and base_delay > 0:
                    delay = base_delay * (2 ** (attempt - 1))
                    self._sleep_fn(delay)

        try:
            fallback_result = fallback_fn()
            return fallback_result, True, total_primary_attempts
        except Exception as fallback_exc:
            if logger is not None:
                log_event(
                    logger,
                    "ERROR",
                    "fallback_failed",
                    correlation_id=correlation_id,
                    primary_error=str(last_error) if last_error else "",
                    fallback_error=str(fallback_exc),
                    error_type=type(fallback_exc).__name__,
                )
            raise
