"""Unit tests for the Resilience layer."""

from __future__ import annotations

import io
import json
import logging
import threading
import unittest
from typing import Any

from backend.config import Settings
from backend.models import TokenCost
from backend.resilience.cache import QueryCache
from backend.resilience.logger import JsonFormatter, get_logger, log_event
from backend.resilience.rate_limiter import (
    BudgetExceededError,
    InputValidator,
    RateLimitExceededError,
    SessionBudgetGuard,
    SlidingWindowRateLimiter,
    ValidationError,
)
from backend.resilience.retry import ResilienceEngine


class FakeClock:
    """Deterministic monotonic clock for unit testing."""

    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeRedisClient:
    """Minimal in-memory stand-in for redis.Redis."""

    def __init__(self, fail_ping: bool = False, fail_ops: bool = False) -> None:
        self.fail_ping = fail_ping
        self.fail_ops = fail_ops
        self.store: dict[str, str] = {}
        self.last_ex: dict[str, int | None] = {}

    def ping(self) -> bool:
        if self.fail_ping:
            raise ConnectionError("Redis unavailable")
        return True

    def get(self, key: str) -> str | None:
        if self.fail_ops:
            raise TimeoutError("Redis read failed")
        return self.store.get(key)

    def set(self, key: str, value: str, ex: int | None = None) -> bool:
        if self.fail_ops:
            raise TimeoutError("Redis write failed")
        self.store[key] = value
        self.last_ex[key] = ex
        return True

    def delete(self, key: str) -> int:
        if self.fail_ops:
            raise TimeoutError("Redis delete failed")
        return 1 if self.store.pop(key, None) is not None else 0


class TestLogger(unittest.TestCase):
    def test_json_formatter_outputs_single_line_json(self) -> None:
        stream = io.StringIO()
        logger = logging.getLogger("test.resilience.json_formatter")
        logger.handlers.clear()
        logger.propagate = False
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

        log_event(
            logger,
            "INFO",
            "query_completed",
            correlation_id="req-123",
            latency_ms=42.5,
            cached=True,
        )

        raw = stream.getvalue().strip()
        self.assertNotIn("\n", raw)
        parsed = json.loads(raw)
        self.assertEqual(parsed["level"], "INFO")
        self.assertEqual(parsed["logger"], "test.resilience.json_formatter")
        self.assertEqual(parsed["message"], "query_completed")
        self.assertEqual(parsed["correlation_id"], "req-123")
        self.assertIn("timestamp", parsed)
        self.assertEqual(parsed["extra"], {"latency_ms": 42.5, "cached": True})

    def test_get_logger_is_idempotent(self) -> None:
        name = "test.resilience.idempotent"
        logging.getLogger(name).handlers.clear()
        l1 = get_logger(name, level="DEBUG")
        l2 = get_logger(name, level="WARNING")
        self.assertIs(l1, l2)
        self.assertEqual(len(l1.handlers), 1)
        self.assertEqual(l1.level, logging.WARNING)


class TestInputValidator(unittest.TestCase):
    def test_valid_session_id_and_message(self) -> None:
        validator = InputValidator(settings=Settings(max_query_length=50))
        sid, msg = validator.validate("user_01-prod", "  Qual o faturamento mensal?  ")
        self.assertEqual(sid, "user_01-prod")
        self.assertEqual(msg, "Qual o faturamento mensal?")

    def test_invalid_session_ids(self) -> None:
        validator = InputValidator()
        for bad in ["", "bad session", "user/1", "abc$123", "a" * 129]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    validator.validate_session_id(bad)

    def test_invalid_messages(self) -> None:
        validator = InputValidator(max_query_length=10)
        for bad in ["", "   \n\t  ", "12345678901", "hello\x00world", "bad\x1bseq", "del\x7f"]:
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValidationError):
                    validator.validate_message(bad)


class TestSlidingWindowRateLimiter(unittest.TestCase):
    def test_rate_limit_enforced_and_recovers_after_window(self) -> None:
        clock = FakeClock()
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10, time_fn=clock)

        self.assertEqual(limiter.check_rate_limit("s1"), 1)
        clock.advance(2.0)
        self.assertEqual(limiter.check_rate_limit("s1"), 0)

        with self.assertRaises(RateLimitExceededError):
            limiter.check_rate_limit("s1")

        # Another session is unaffected
        self.assertEqual(limiter.check_rate_limit("s2"), 1)

        # Advance past first request (t=1000 -> window expires at t=1010)
        clock.advance(8.0)
        self.assertEqual(limiter.remaining("s1"), 1)
        self.assertEqual(limiter.check_rate_limit("s1"), 0)

    def test_thread_safety(self) -> None:
        limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
        successes = 0
        failures = 0
        lock = threading.Lock()

        def worker() -> None:
            nonlocal successes, failures
            for _ in range(5):
                try:
                    limiter.check_rate_limit("shared-session")
                    with lock:
                        successes += 1
                except RateLimitExceededError:
                    with lock:
                        failures += 1

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(successes, 20)
        self.assertEqual(failures, 20)


class TestSessionBudgetGuard(unittest.TestCase):
    def test_budget_tracking_and_enforcement(self) -> None:
        guard = SessionBudgetGuard(budget_limit_usd=0.05)

        initial = guard.check_budget("s1")
        self.assertEqual(initial.total_requests, 0)
        self.assertAlmostEqual(initial.remaining_budget_usd, 0.05)

        s1 = guard.record_cost("s1", TokenCost(total_tokens=1000, cost_usd=0.03))
        self.assertEqual(s1.total_requests, 1)
        self.assertEqual(s1.total_tokens, 1000)
        self.assertAlmostEqual(s1.total_cost_usd, 0.03)
        self.assertAlmostEqual(s1.remaining_budget_usd, 0.02)

        guard.record_cost("s1", TokenCost(total_tokens=800, cost_usd=0.02))
        summary = guard.get_summary("s1")
        self.assertEqual(summary.total_requests, 2)
        self.assertAlmostEqual(summary.remaining_budget_usd, 0.0)

        with self.assertRaises(BudgetExceededError):
            guard.check_budget("s1")

        # Separate session still has full budget
        other = guard.check_budget("s2")
        self.assertAlmostEqual(other.remaining_budget_usd, 0.05)


class TestQueryCache(unittest.TestCase):
    def test_build_key_is_deterministic_sha256(self) -> None:
        k1 = QueryCache.build_key(
            "sql_query",
            "pt",
            "  Vendas   por  Região ",
            {"region": "Sul", "period_days": 30},
        )
        k2 = QueryCache.build_key(
            "sql_query",
            "pt",
            "vendas por região",
            {"period_days": 30, "region": "Sul"},
        )
        k3 = QueryCache.build_key(
            "sql_query",
            "en",
            "vendas por região",
            {"period_days": 30, "region": "Sul"},
        )
        self.assertEqual(len(k1), 64)
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k3)

    def test_memory_cache_ttl_and_lru(self) -> None:
        clock = FakeClock()
        cache = QueryCache(
            redis_url="",
            default_ttl_seconds=10,
            max_memory_items=2,
            time_fn=clock,
        )
        self.assertEqual(cache.backend_name(), "memory")
        self.assertTrue(cache.ping())

        cache.set("k1", {"answer": "one"})
        cache.set("k2", {"answer": "two"})
        # Touch k1 so k2 becomes least-recently-used
        self.assertEqual(cache.get("k1"), {"answer": "one"})
        cache.set("k3", {"answer": "three"})

        self.assertIsNone(cache.get("k2"))
        self.assertEqual(cache.get("k1"), {"answer": "one"})
        self.assertEqual(cache.get("k3"), {"answer": "three"})

        clock.advance(11.0)
        self.assertIsNone(cache.get("k1"))
        self.assertIsNone(cache.get("k3"))

    def test_redis_backend_and_graceful_fallback(self) -> None:
        fake_redis = FakeRedisClient()
        cache = QueryCache(redis_client=fake_redis, default_ttl_seconds=60)
        self.assertEqual(cache.backend_name(), "redis")
        self.assertTrue(cache.ping())

        cache.set("abc", {"ok": True})
        self.assertEqual(fake_redis.last_ex["abc"], 60)
        self.assertEqual(cache.get("abc"), {"ok": True})

        # Unreachable Redis at init falls back to memory
        broken_redis = FakeRedisClient(fail_ping=True)
        fallback_cache = QueryCache(redis_client=broken_redis)
        self.assertEqual(fallback_cache.backend_name(), "memory")
        self.assertTrue(fallback_cache.ping())
        fallback_cache.set("m1", {"v": 1})
        self.assertEqual(fallback_cache.get("m1"), {"v": 1})

        # Mid-flight Redis failure falls back cleanly to memory
        fake_redis.fail_ops = True
        cache.set("mid", {"resilient": 1})
        self.assertEqual(cache.get("mid"), {"resilient": 1})


class TestResilienceEngine(unittest.TestCase):
    def test_primary_succeeds_without_retry(self) -> None:
        sleeps: list[float] = []
        engine = ResilienceEngine(sleep_fn=sleeps.append)

        result, used_fallback, attempts = engine.execute_with_fallback(
            primary_fn=lambda: "primary-ok",
            fallback_fn=lambda: "fallback",
            max_retries=2,
            base_delay=0.05,
        )
        self.assertEqual(result, "primary-ok")
        self.assertFalse(used_fallback)
        self.assertEqual(attempts, 1)
        self.assertEqual(sleeps, [])

    def test_retries_with_exponential_backoff_then_succeeds(self) -> None:
        sleeps: list[float] = []
        engine = ResilienceEngine(sleep_fn=sleeps.append)
        calls = 0

        def flaky_primary() -> str:
            nonlocal calls
            calls += 1
            if calls < 3:
                raise RuntimeError(f"boom-{calls}")
            return "recovered"

        stream = io.StringIO()
        logger = logging.getLogger("test.resilience.retry_succeeds")
        logger.handlers.clear()
        logger.propagate = False
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

        result, used_fallback, attempts = engine.execute_with_fallback(
            primary_fn=flaky_primary,
            fallback_fn=lambda: "fallback",
            max_retries=2,
            base_delay=0.01,
            logger=logger,
            correlation_id="corr-1",
        )

        self.assertEqual(result, "recovered")
        self.assertFalse(used_fallback)
        self.assertEqual(attempts, 3)
        self.assertEqual(sleeps, [0.01, 0.02])

        lines = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(entry["level"] == "WARNING" for entry in lines))
        self.assertEqual(lines[0]["correlation_id"], "corr-1")

    def test_primary_exhausted_uses_fallback(self) -> None:
        sleeps: list[float] = []
        engine = ResilienceEngine(sleep_fn=sleeps.append)

        stream = io.StringIO()
        logger = logging.getLogger("test.resilience.retry_fallback")
        logger.handlers.clear()
        logger.propagate = False
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)

        def always_fail() -> str:
            raise ValueError("upstream timeout")

        result, used_fallback, attempts = engine.execute_with_fallback(
            primary_fn=always_fail,
            fallback_fn=lambda: "fallback-ok",
            max_retries=2,
            base_delay=0.01,
            logger=logger,
            correlation_id="corr-2",
        )

        self.assertEqual(result, "fallback-ok")
        self.assertTrue(used_fallback)
        self.assertEqual(attempts, 3)
        self.assertEqual(sleeps, [0.01, 0.02])

        lines = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
        self.assertEqual([entry["level"] for entry in lines], ["WARNING", "WARNING", "ERROR"])
        self.assertEqual(lines[-1]["message"], "primary_exhausted_using_fallback")


if __name__ == "__main__":
    unittest.main()
