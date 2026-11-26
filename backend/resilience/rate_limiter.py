"""Input validation, sliding-window rate limiting, and per-session USD budget guards."""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from backend.config import Settings
from backend.models import SessionCostSummary, TokenCost

_SESSION_ID_RE = re.compile(r"\A[a-zA-Z0-9_-]{1,128}\Z")
# Reject ASCII C0/DEL and C1 control characters while permitting standard whitespace (\t, \n, \r).
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class ValidationError(Exception):
    """Raised when user input fails schema, length, or character validation."""


class RateLimitExceededError(Exception):
    """Raised when a session exceeds its allowed request rate."""


class BudgetExceededError(Exception):
    """Raised when a session exhausts its configured USD budget."""


class InputValidator:
    """Validate incoming session identifiers and analytics chat messages."""

    def __init__(
        self,
        max_query_length: int | None = None,
        settings: Settings | None = None,
    ) -> None:
        resolved_length = (
            max_query_length
            if max_query_length is not None
            else (settings.max_query_length if settings is not None else Settings().max_query_length)
        )
        if resolved_length <= 0:
            raise ValueError("max_query_length must be positive")
        self.max_query_length = resolved_length

    def validate_session_id(self, session_id: str) -> str:
        """Validate session_id is non-empty, <= 128 chars, and matches [a-zA-Z0-9_-]."""
        if not isinstance(session_id, str) or not session_id:
            raise ValidationError("session_id must be a non-empty string")
        if len(session_id) > 128:
            raise ValidationError("session_id must not exceed 128 characters")
        if not _SESSION_ID_RE.match(session_id):
            raise ValidationError(
                "session_id contains invalid characters; allowed pattern is [a-zA-Z0-9_-]"
            )
        return session_id

    def validate_message(self, message: str) -> str:
        """Validate message has no control chars, is non-empty after strip, and fits max length."""
        if not isinstance(message, str):
            raise ValidationError("message must be a string")
        if _CONTROL_CHAR_RE.search(message):
            raise ValidationError("message contains disallowed control characters")
        cleaned = message.strip()
        if not cleaned:
            raise ValidationError("message must not be empty")
        if len(cleaned) > self.max_query_length:
            raise ValidationError(
                f"message length ({len(cleaned)}) exceeds maximum ({self.max_query_length})"
            )
        return cleaned

    def validate(self, session_id: str, message: str) -> tuple[str, str]:
        """Validate both session_id and message, returning normalized values."""
        return self.validate_session_id(session_id), self.validate_message(message)


class SlidingWindowRateLimiter:
    """Thread-safe per-session sliding-window rate limiter."""

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: int = 60,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._time_fn = time_fn or time.monotonic
        self._lock = threading.Lock()
        self._requests: dict[str, deque[float]] = {}

    def _prune(self, timestamps: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()

    def check_rate_limit(self, session_id: str) -> int:
        """Record a request for session_id or raise RateLimitExceededError.

        Returns the number of remaining requests in the current window.
        """
        now = self._time_fn()
        with self._lock:
            timestamps = self._requests.setdefault(session_id, deque())
            self._prune(timestamps, now)
            if len(timestamps) >= self.max_requests:
                retry_after = max(0.0, self.window_seconds - (now - timestamps[0]))
                raise RateLimitExceededError(
                    f"Rate limit exceeded for session '{session_id}': "
                    f"max {self.max_requests} requests per {self.window_seconds}s "
                    f"(retry in {retry_after:.2f}s)"
                )
            timestamps.append(now)
            return self.max_requests - len(timestamps)

    def remaining(self, session_id: str) -> int:
        """Return how many requests remain for session_id without consuming a slot."""
        now = self._time_fn()
        with self._lock:
            timestamps = self._requests.get(session_id)
            if timestamps is None:
                return self.max_requests
            self._prune(timestamps, now)
            return max(0, self.max_requests - len(timestamps))

    def reset(self, session_id: str | None = None) -> None:
        """Clear recorded request timestamps for a specific session or all sessions."""
        with self._lock:
            if session_id is None:
                self._requests.clear()
            else:
                self._requests.pop(session_id, None)


@dataclass
class _SessionUsage:
    total_requests: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0


class SessionBudgetGuard:
    """Thread-safe per-session USD spend tracker and budget enforcer."""

    def __init__(self, budget_limit_usd: float = 0.50) -> None:
        if budget_limit_usd < 0:
            raise ValueError("budget_limit_usd must be non-negative")
        self.budget_limit_usd = float(budget_limit_usd)
        self._lock = threading.Lock()
        self._usage: dict[str, _SessionUsage] = {}

    def _build_summary(self, session_id: str, usage: _SessionUsage) -> SessionCostSummary:
        remaining = max(0.0, round(self.budget_limit_usd - usage.total_cost_usd, 8))
        return SessionCostSummary(
            session_id=session_id,
            total_requests=usage.total_requests,
            total_tokens=usage.total_tokens,
            total_cost_usd=usage.total_cost_usd,
            budget_limit_usd=self.budget_limit_usd,
            remaining_budget_usd=remaining,
        )

    def check_budget(self, session_id: str) -> SessionCostSummary:
        """Verify that the session has remaining budget; raise BudgetExceededError if not."""
        with self._lock:
            usage = self._usage.get(session_id, _SessionUsage())
            if usage.total_cost_usd >= self.budget_limit_usd:
                raise BudgetExceededError(
                    f"Session '{session_id}' exceeded budget limit of "
                    f"${self.budget_limit_usd:.4f} (spent ${usage.total_cost_usd:.4f})"
                )
            return self._build_summary(session_id, usage)

    def record_cost(self, session_id: str, cost: TokenCost) -> SessionCostSummary:
        """Accumulate token and USD cost for a completed request."""
        with self._lock:
            usage = self._usage.setdefault(session_id, _SessionUsage())
            usage.total_requests += 1
            usage.total_tokens += max(0, int(cost.total_tokens))
            usage.total_cost_usd = round(usage.total_cost_usd + max(0.0, float(cost.cost_usd)), 8)
            return self._build_summary(session_id, usage)

    def get_summary(self, session_id: str) -> SessionCostSummary:
        """Return the current cumulative usage and remaining budget for session_id."""
        with self._lock:
            usage = self._usage.get(session_id, _SessionUsage())
            return self._build_summary(session_id, usage)
