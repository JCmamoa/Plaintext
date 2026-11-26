"""Deterministic intent router for analytics queries."""

from __future__ import annotations

import re

from backend.models import IntentType

_SIMULATION_PHRASE_RE = re.compile(
    r"\b(?:"
    r"simule|simula[çc][aã]o|cen[aá]rio|e\s+se|projete|impacto|aumentar|reduzir|"
    r"simulate|simulation|scenario|what\s+if|forecast|impact|increase|decrease"
    r")\b",
    re.IGNORECASE | re.UNICODE,
)

_DELTA_PERCENT_RE = re.compile(r"(?:^|\s)[+-]\s*(?:\d+(?:[.,]\d+)?)?\s*%")

_SQL_QUERY_PHRASE_RE = re.compile(
    r"\b(?:"
    r"receita|vendas|faturamento|margem|top|ranking|total|m[eé]dia|"
    r"por\s+regi[aã]o|por\s+categoria|clientes|produtos|"
    r"revenue|sales|margin|average|by\s+region|by\s+category|customers|products|"
    r"kpi|kpis|churn"
    r")\b",
    re.IGNORECASE | re.UNICODE,
)


def route_intent(text: str) -> IntentType:
    """Classify an incoming analytics message into an intent type.

    Priority order:
    1. 'scenario_simulation' when what-if / simulation / delta-percentage cues appear.
    2. 'sql_query' when structured business metrics / grouping / SQL cues appear.
    3. 'general_analytics' otherwise.
    """
    if not text or not text.strip():
        return "general_analytics"

    normalized = text.strip()

    if _SIMULATION_PHRASE_RE.search(normalized) or _DELTA_PERCENT_RE.search(normalized):
        return "scenario_simulation"

    if _SQL_QUERY_PHRASE_RE.search(normalized):
        return "sql_query"

    return "general_analytics"
