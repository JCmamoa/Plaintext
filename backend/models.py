"""Shared domain models and API contracts across all 4 architectural layers."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Language = Literal["pt", "en"]
IntentType = Literal["sql_query", "scenario_simulation", "general_analytics"]
ChartType = Literal["bar", "line", "pie", "scatter", "table", "none"]


@dataclass
class ChartSpec:
    """Specification for dynamic Plotly chart rendering in the frontend."""

    chart_type: ChartType = "none"
    title: str = ""
    x: str = ""
    y: str = ""
    color: str = ""
    data: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TokenCost:
    """Cost and token accounting for a single request."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    model_used: str = ""
    used_fallback: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SessionCostSummary:
    """Cumulative session usage and remaining budget."""

    session_id: str
    total_requests: int
    total_tokens: int
    total_cost_usd: float
    budget_limit_usd: float
    remaining_budget_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SimulationParameters:
    """Structured parameters for the Pandas what-if scenario engine."""

    price_delta_pct: float = 0.0
    volume_delta_pct: float = 0.0
    cost_delta_pct: float = 0.0
    churn_delta_pct: float = 0.0
    horizon_months: int = 6
    region: str | None = None
    category: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StructuredAIPlan:
    """Structured output returned by the AI layer."""

    intent: IntentType
    language: Language
    sql: str = ""
    explanation: str = ""
    chart_type: ChartType = "bar"
    chart_title: str = ""
    x_field: str = ""
    y_field: str = ""
    color_field: str = ""
    simulation: SimulationParameters | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return data


@dataclass
class ChatRequest:
    """Incoming request from the Streamlit frontend to FastAPI."""

    session_id: str
    message: str
    language_hint: Language | None = None
    region_filter: str | None = None
    category_filter: str | None = None
    period_days: int | None = None


@dataclass
class ChatResponse:
    """Structured response returned by FastAPI to the Streamlit frontend."""

    request_id: str
    session_id: str
    language: Language
    intent: IntentType
    answer: str
    sql_executed: str | None = None
    rows: list[dict[str, Any]] = field(default_factory=list)
    simulation_summary: dict[str, Any] | None = None
    chart: ChartSpec = field(default_factory=ChartSpec)
    cached: bool = False
    cost: TokenCost = field(default_factory=TokenCost)
    session_cost: SessionCostSummary | None = None
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "session_id": self.session_id,
            "language": self.language,
            "intent": self.intent,
            "answer": self.answer,
            "sql_executed": self.sql_executed,
            "rows": self.rows,
            "simulation_summary": self.simulation_summary,
            "chart": self.chart.to_dict(),
            "cached": self.cached,
            "cost": self.cost.to_dict(),
            "session_cost": (
                self.session_cost.to_dict() if self.session_cost else None
            ),
            "warnings": self.warnings,
        }
