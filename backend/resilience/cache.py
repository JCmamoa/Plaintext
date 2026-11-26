"""Query result cache supporting Redis with seamless thread-safe in-memory TTL fallback."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from typing import Any, Callable

try:
    import redis  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    redis = None  # type: ignore[assignment]


class QueryCache:
    """Cache query responses in Redis when available, or in a thread-safe TTL memory store."""

    def __init__(
        self,
        redis_url: str = "",
        default_ttl_seconds: int = 300,
        max_memory_items: int = 1000,
        redis_client: Any = None,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        if default_ttl_seconds <= 0:
            raise ValueError("default_ttl_seconds must be positive")
        if max_memory_items <= 0:
            raise ValueError("max_memory_items must be positive")

        self.redis_url = redis_url
        self.default_ttl_seconds = default_ttl_seconds
        self.max_memory_items = max_memory_items
        self._time_fn = time_fn or time.monotonic
        self._lock = threading.Lock()
        self._memory: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._redis_client: Any = None

        self._init_redis(redis_client)

    def _init_redis(self, redis_client: Any) -> None:
        candidate = redis_client
        if candidate is None and self.redis_url and redis is not None:
            try:
                candidate = redis.Redis.from_url(
                    self.redis_url,
                    decode_responses=True,
                    socket_connect_timeout=1.0,
                    socket_timeout=1.0,
                )
            except Exception:
                candidate = None

        if candidate is not None:
            try:
                if candidate.ping():
                    self._redis_client = candidate
            except Exception:
                self._redis_client = None

    def backend_name(self) -> str:
        """Return the active cache backend identifier ('redis' or 'memory')."""
        return "redis" if self._redis_client is not None else "memory"

    def ping(self) -> bool:
        """Return True if the active cache backend is reachable."""
        if self._redis_client is not None:
            try:
                return bool(self._redis_client.ping())
            except Exception:
                return False
        return True

    @staticmethod
    def build_key(
        intent: str,
        language: str,
        normalized_query: str,
        filters: dict[str, Any] | None = None,
    ) -> str:
        """Build a deterministic SHA-256 cache key from query intent, language, text, and filters."""
        cleaned_query = " ".join(normalized_query.strip().lower().split())
        canonical_filters = json.dumps(
            filters or {},
            sort_keys=True,
            separators=(",", ":"),
            default=str,
            ensure_ascii=False,
        )
        payload = f"{intent}|{language}|{cleaned_query}|{canonical_filters}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _evict_expired_locked(self, now: float) -> None:
        expired_keys = [k for k, (expires_at, _) in self._memory.items() if expires_at <= now]
        for key in expired_keys:
            del self._memory[key]

    def _get_memory(self, key: str) -> dict[str, Any] | None:
        now = self._time_fn()
        with self._lock:
            entry = self._memory.get(key)
            if entry is None:
                return None
            expires_at, raw = entry
            if expires_at <= now:
                del self._memory[key]
                return None
            self._memory.move_to_end(key)
        return json.loads(raw)

    def _set_memory(self, key: str, payload: str, ttl: int) -> None:
        now = self._time_fn()
        with self._lock:
            self._evict_expired_locked(now)
            if key in self._memory:
                del self._memory[key]
            elif len(self._memory) >= self.max_memory_items:
                self._memory.popitem(last=False)
            self._memory[key] = (now + ttl, payload)

    def get(self, key: str) -> dict[str, Any] | None:
        """Retrieve a cached dictionary by key, or None if missing or expired."""
        if self._redis_client is not None:
            try:
                raw = self._redis_client.get(key)
                if raw is None:
                    return None
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                return json.loads(raw)
            except Exception:
                # Fall back to in-memory cache if Redis errors mid-flight.
                pass
        return self._get_memory(key)

    def set(
        self,
        key: str,
        value: dict[str, Any],
        ttl_seconds: int | None = None,
    ) -> None:
        """Store a JSON-serializable dictionary under key with TTL."""
        ttl = self.default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl <= 0:
            self.delete(key)
            return

        payload = json.dumps(value, default=str, ensure_ascii=False)
        if self._redis_client is not None:
            try:
                self._redis_client.set(key, payload, ex=ttl)
                return
            except Exception:
                # Fall back to in-memory cache if Redis write fails.
                pass
        self._set_memory(key, payload, ttl)

    def delete(self, key: str) -> None:
        """Remove a key from the active cache stores."""
        if self._redis_client is not None:
            try:
                self._redis_client.delete(key)
            except Exception:
                pass
        with self._lock:
            self._memory.pop(key, None)

    def clear(self) -> None:
        """Clear all entries from the in-memory fallback store."""
        with self._lock:
            self._memory.clear()
