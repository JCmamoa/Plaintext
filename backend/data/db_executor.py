"""Read-only database execution layer supporting PostgreSQL and SQLite fallback."""

from __future__ import annotations

import sqlite3
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from backend.config import Settings
from backend.data.sql_validator import validate_readonly_sql
from db.seed_sqlite import ensure_sqlite_db

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - optional dependency locally
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]


def _normalize_value(value: Any) -> Any:
    """Convert database-specific scalar types into JSON-friendly Python primitives."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: _normalize_value(v) for k, v in row.items()} for row in rows]


class ReadOnlyDBExecutor:
    """Executes validated read-only SELECT queries against PostgreSQL or SQLite."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self._use_postgres = bool(self.settings.database_url.strip()) and psycopg is not None
        self._sqlite_resolved_path: str = ""

        if not self._use_postgres:
            seeded_path = ensure_sqlite_db(self.settings.sqlite_path)
            self._sqlite_resolved_path = str(Path(seeded_path).resolve())

    def backend_name(self) -> str:
        """Return active database backend identifier."""
        return "postgresql" if self._use_postgres else "sqlite"

    def _connect_sqlite_readonly(self) -> sqlite3.Connection:
        timeout_sec = max(0.1, self.settings.db_query_timeout_ms / 1000.0)
        uri = f"file:{Path(self._sqlite_resolved_path).as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=timeout_sec)
        conn.row_factory = sqlite3.Row

        deadline = time.monotonic() + timeout_sec
        conn.set_progress_handler(
            lambda: 1 if time.monotonic() > deadline else 0,
            1000,
        )
        return conn

    def _connect_postgres_readonly(self) -> Any:
        timeout_ms = max(100, int(self.settings.db_query_timeout_ms))
        options = f"-c default_transaction_read_only=on -c statement_timeout={timeout_ms}"
        return psycopg.connect(
            self.settings.database_url,
            options=options,
            row_factory=dict_row,
        )

    def execute_select(self, sql: str) -> list[dict[str, Any]]:
        """Validate SQL as strict read-only and return normalized result rows."""
        sanitized_sql = validate_readonly_sql(sql, max_rows=self.settings.db_max_rows)

        if self._use_postgres:
            with self._connect_postgres_readonly() as conn:
                with conn.cursor() as cur:
                    cur.execute(sanitized_sql)
                    rows = cur.fetchall()
            return _normalize_rows([dict(r) for r in rows])

        conn = self._connect_sqlite_readonly()
        try:
            cur = conn.execute(sanitized_sql)
            rows = [dict(row) for row in cur.fetchall()]
            return _normalize_rows(rows)
        finally:
            conn.close()

    def ping(self) -> bool:
        """Verify database connectivity with a minimal read-only query."""
        try:
            rows = self.execute_select("SELECT 1 AS ok")
            return bool(rows and rows[0].get("ok") == 1)
        except Exception:
            return False

    def get_filter_options(self) -> dict[str, list[str]]:
        """Fetch distinct filter dimensions from the analytics schema."""
        regions = [
            str(r["region"])
            for r in self.execute_select(
                "SELECT DISTINCT region FROM monthly_kpis ORDER BY region"
            )
        ]
        categories = [
            str(r["category"])
            for r in self.execute_select(
                "SELECT DISTINCT category FROM products ORDER BY category"
            )
        ]
        segments = [
            str(r["segment"])
            for r in self.execute_select(
                "SELECT DISTINCT segment FROM customers ORDER BY segment"
            )
        ]
        months = [
            str(r["month"])
            for r in self.execute_select(
                "SELECT DISTINCT month FROM monthly_kpis ORDER BY month"
            )
        ]
        return {
            "regions": regions,
            "categories": categories,
            "segments": segments,
            "months": months,
        }
