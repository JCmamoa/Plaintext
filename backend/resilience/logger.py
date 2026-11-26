"""Structured single-line JSON logging utilities with correlation ID support."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

_STANDARD_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
        "correlation_id",
        "extra",
    }
)


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a LogRecord into a compact single-line JSON string."""
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", ""),
        }

        extra_meta: dict[str, Any] = {}
        explicit_extra = getattr(record, "extra", None)
        if isinstance(explicit_extra, dict):
            extra_meta.update(explicit_extra)

        for key, value in record.__dict__.items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                extra_meta[key] = value

        if record.exc_info:
            extra_meta["exception"] = self.formatException(record.exc_info)

        if extra_meta:
            payload["extra"] = extra_meta

        return json.dumps(payload, default=str, ensure_ascii=False, separators=(",", ":"))


def _resolve_level(level: str | int) -> int:
    """Convert a string or integer log level into a numeric logging constant."""
    if isinstance(level, int):
        return level
    resolved = logging.getLevelName(level.upper())
    if isinstance(resolved, int):
        return resolved
    return logging.INFO


def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    """Return a configured logger emitting single-line JSON to stdout."""
    logger = logging.getLogger(name)
    numeric_level = _resolve_level(level)
    logger.setLevel(numeric_level)
    logger.propagate = False

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        handler.setLevel(numeric_level)
        logger.addHandler(handler)
    else:
        for handler in logger.handlers:
            handler.setLevel(numeric_level)
            if not isinstance(handler.formatter, JsonFormatter):
                handler.setFormatter(JsonFormatter())

    return logger


def log_event(
    logger: logging.Logger,
    level: str | int,
    event: str,
    correlation_id: str = "",
    **fields: Any,
) -> None:
    """Emit a structured log event with correlation_id and optional extra metadata."""
    numeric_level = _resolve_level(level)
    extra_payload: dict[str, Any] = {"correlation_id": correlation_id}
    if fields:
        extra_payload["extra"] = fields
    logger.log(numeric_level, event, extra=extra_payload)
