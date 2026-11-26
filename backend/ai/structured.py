"""Structured output schemas and strict validation for the AI layer."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Literal

from backend.models import (
    ChartType,
    IntentType,
    Language,
    SimulationParameters,
    StructuredAIPlan,
)

VALID_INTENTS: tuple[IntentType, ...] = (
    "sql_query",
    "scenario_simulation",
    "general_analytics",
)
VALID_LANGUAGES: tuple[Language, ...] = ("pt", "en")
VALID_CHART_TYPES: tuple[ChartType, ...] = (
    "bar",
    "line",
    "pie",
    "scatter",
    "table",
    "none",
)

DELTA_PCT_MIN = -95.0
DELTA_PCT_MAX = 500.0
HORIZON_MONTHS_MIN = 1
HORIZON_MONTHS_MAX = 36

_CODE_FENCE_RE = re.compile(
    r"^\s*```(?:json|JSON)?\s*\n?(.*?)\n?\s*```\s*$",
    re.DOTALL,
)


class StructuredOutputError(Exception):
    """Raised when an LLM output cannot be parsed or fails schema validation."""


try:
    from pydantic import BaseModel, Field  # type: ignore[import-not-found]

    PYDANTIC_AVAILABLE = True

    class SimulationParametersSchema(BaseModel):
        """Optional Pydantic mirror for SimulationParameters."""

        price_delta_pct: float = Field(
            default=0.0, ge=DELTA_PCT_MIN, le=DELTA_PCT_MAX
        )
        volume_delta_pct: float = Field(
            default=0.0, ge=DELTA_PCT_MIN, le=DELTA_PCT_MAX
        )
        cost_delta_pct: float = Field(
            default=0.0, ge=DELTA_PCT_MIN, le=DELTA_PCT_MAX
        )
        churn_delta_pct: float = Field(
            default=0.0, ge=DELTA_PCT_MIN, le=DELTA_PCT_MAX
        )
        horizon_months: int = Field(
            default=6, ge=HORIZON_MONTHS_MIN, le=HORIZON_MONTHS_MAX
        )
        region: str | None = Field(default=None)
        category: str | None = Field(default=None)

    class StructuredAIPlanSchema(BaseModel):
        """Optional Pydantic mirror for StructuredAIPlan."""

        intent: Literal["sql_query", "scenario_simulation", "general_analytics"]
        language: Literal["pt", "en"]
        sql: str = Field(default="")
        explanation: str = Field(..., min_length=1)
        chart_type: Literal["bar", "line", "pie", "scatter", "table", "none"] = Field(
            default="bar"
        )
        chart_title: str = Field(default="")
        x_field: str = Field(default="")
        y_field: str = Field(default="")
        color_field: str = Field(default="")
        simulation: SimulationParametersSchema | None = Field(default=None)

except ImportError:  # pragma: no cover - standard path without pydantic
    PYDANTIC_AVAILABLE = False
    SimulationParametersSchema = None  # type: ignore[assignment,misc]
    StructuredAIPlanSchema = None  # type: ignore[assignment,misc]


def _extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Strip optional markdown code fences and decode JSON into a dictionary."""
    text = raw_text.strip()
    if not text:
        raise StructuredOutputError("Empty LLM response; expected JSON object.")

    fence_match = _CODE_FENCE_RE.match(text)
    if fence_match:
        text = fence_match.group(1).strip()
    elif "```" in text:
        inner_match = re.search(
            r"```(?:json|JSON)?\s*\n?(.*?)\n?\s*```",
            text,
            re.DOTALL,
        )
        if inner_match:
            text = inner_match.group(1).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        # Attempt recovery only when an embedded JSON object is surrounded by prose.
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
            except json.JSONDecodeError as inner_exc:
                raise StructuredOutputError(
                    f"Invalid JSON in structured output: {inner_exc}"
                ) from inner_exc
        else:
            raise StructuredOutputError(
                f"Invalid JSON in structured output: {exc}"
            ) from exc

    if not isinstance(parsed, dict):
        raise StructuredOutputError(
            f"Expected JSON object for structured plan, got {type(parsed).__name__}."
        )
    return parsed


def _validate_enum(
    value: Any,
    valid_values: tuple[str, ...],
    default: str,
    field_name: str,
) -> str:
    """Validate a string enum field, falling back to default only when omitted."""
    if value is None or value == "":
        candidate = default
    elif isinstance(value, str):
        candidate = value.strip()
    else:
        raise StructuredOutputError(
            f"Field '{field_name}' must be a string, got {type(value).__name__}."
        )

    if candidate not in valid_values:
        raise StructuredOutputError(
            f"Invalid {field_name} '{candidate}'. Expected one of {valid_values}."
        )
    return candidate


def _parse_optional_str(value: Any, field_name: str) -> str:
    """Parse an optional string field, coercing None to empty string."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise StructuredOutputError(
            f"Field '{field_name}' must be a string, got {type(value).__name__}."
        )
    return value.strip()


def _parse_nullable_str(value: Any, field_name: str) -> str | None:
    """Parse a nullable string field, converting blank strings to None."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise StructuredOutputError(
            f"Field '{field_name}' must be a string or null, got {type(value).__name__}."
        )
    cleaned = value.strip()
    return cleaned if cleaned else None


def _parse_clamped_float(
    value: Any,
    default: float,
    min_value: float,
    max_value: float,
    field_name: str,
) -> float:
    """Parse a finite numeric value and clamp it into [min_value, max_value]."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise StructuredOutputError(
            f"Field '{field_name}' must be numeric, got bool."
        )
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise StructuredOutputError(
            f"Field '{field_name}' must be numeric, got {value!r}."
        ) from exc

    if math.isnan(numeric) or math.isinf(numeric):
        raise StructuredOutputError(
            f"Field '{field_name}' must be a finite number, got {value!r}."
        )

    clamped = max(min_value, min(max_value, numeric))
    return round(clamped, 4)


def _parse_clamped_int(
    value: Any,
    default: int,
    min_value: int,
    max_value: int,
    field_name: str,
) -> int:
    """Parse a finite numeric value as an integer clamped into [min_value, max_value]."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise StructuredOutputError(
            f"Field '{field_name}' must be an integer, got bool."
        )
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise StructuredOutputError(
            f"Field '{field_name}' must be an integer, got {value!r}."
        ) from exc

    if math.isnan(numeric) or math.isinf(numeric):
        raise StructuredOutputError(
            f"Field '{field_name}' must be a finite integer, got {value!r}."
        )

    as_int = int(round(numeric))
    return max(min_value, min(max_value, as_int))


def _parse_simulation(
    raw_sim: Any,
    intent: IntentType,
) -> SimulationParameters | None:
    """Parse and clamp simulation parameters when present or required by intent."""
    if raw_sim is None:
        return SimulationParameters() if intent == "scenario_simulation" else None

    if not isinstance(raw_sim, dict):
        raise StructuredOutputError(
            f"Field 'simulation' must be an object or null, got {type(raw_sim).__name__}."
        )

    return SimulationParameters(
        price_delta_pct=_parse_clamped_float(
            raw_sim.get("price_delta_pct"),
            0.0,
            DELTA_PCT_MIN,
            DELTA_PCT_MAX,
            "simulation.price_delta_pct",
        ),
        volume_delta_pct=_parse_clamped_float(
            raw_sim.get("volume_delta_pct"),
            0.0,
            DELTA_PCT_MIN,
            DELTA_PCT_MAX,
            "simulation.volume_delta_pct",
        ),
        cost_delta_pct=_parse_clamped_float(
            raw_sim.get("cost_delta_pct"),
            0.0,
            DELTA_PCT_MIN,
            DELTA_PCT_MAX,
            "simulation.cost_delta_pct",
        ),
        churn_delta_pct=_parse_clamped_float(
            raw_sim.get("churn_delta_pct"),
            0.0,
            DELTA_PCT_MIN,
            DELTA_PCT_MAX,
            "simulation.churn_delta_pct",
        ),
        horizon_months=_parse_clamped_int(
            raw_sim.get("horizon_months"),
            6,
            HORIZON_MONTHS_MIN,
            HORIZON_MONTHS_MAX,
            "simulation.horizon_months",
        ),
        region=_parse_nullable_str(raw_sim.get("region"), "simulation.region"),
        category=_parse_nullable_str(raw_sim.get("category"), "simulation.category"),
    )


def parse_structured_plan(
    raw_json_or_dict: str | dict[str, Any],
    default_lang: Language = "pt",
    default_intent: IntentType = "sql_query",
) -> StructuredAIPlan:
    """Parse and strictly validate a raw JSON string or dict into StructuredAIPlan."""
    if isinstance(raw_json_or_dict, str):
        payload = _extract_json_payload(raw_json_or_dict)
    elif isinstance(raw_json_or_dict, dict):
        payload = dict(raw_json_or_dict)
    else:
        raise StructuredOutputError(
            f"Expected JSON string or dict, got {type(raw_json_or_dict).__name__}."
        )

    intent = _validate_enum(
        payload.get("intent"),
        VALID_INTENTS,
        default_intent,
        "intent",
    )
    language = _validate_enum(
        payload.get("language"),
        VALID_LANGUAGES,
        default_lang,
        "language",
    )

    x_field = _parse_optional_str(payload.get("x_field"), "x_field")
    y_field = _parse_optional_str(payload.get("y_field"), "y_field")
    default_chart: ChartType = "bar" if (x_field and y_field) else "none"
    chart_type = _validate_enum(
        payload.get("chart_type"),
        VALID_CHART_TYPES,
        default_chart,
        "chart_type",
    )

    explanation = _parse_optional_str(payload.get("explanation"), "explanation")
    if not explanation:
        raise StructuredOutputError(
            "Field 'explanation' must be a non-empty string."
        )

    sql = _parse_optional_str(payload.get("sql"), "sql")
    chart_title = _parse_optional_str(payload.get("chart_title"), "chart_title")
    color_field = _parse_optional_str(payload.get("color_field"), "color_field")
    simulation = _parse_simulation(payload.get("simulation"), intent)

    return StructuredAIPlan(
        intent=intent,  # type: ignore[arg-type]
        language=language,  # type: ignore[arg-type]
        sql=sql,
        explanation=explanation,
        chart_type=chart_type,  # type: ignore[arg-type]
        chart_title=chart_title,
        x_field=x_field,
        y_field=y_field,
        color_field=color_field,
        simulation=simulation,
    )
