"""LLM provider abstractions, HTTP clients, bilingual mock planner, and cost accounting."""

from __future__ import annotations

import json
import re
import unicodedata
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from backend.ai.structured import (
    DELTA_PCT_MAX,
    DELTA_PCT_MIN,
    HORIZON_MONTHS_MAX,
    HORIZON_MONTHS_MIN,
    StructuredOutputError,
    parse_structured_plan,
)
from backend.config import Settings
from backend.models import IntentType, Language, StructuredAIPlan

DATABASE_SCHEMA_DESCRIPTION = """
Available database tables (PostgreSQL & SQLite compatible standard SQL ONLY):
1. products(product_id, sku, name, category, unit_price, unit_cost)
   - categories: 'SaaS', 'Hardware', 'Services', 'Analytics'
2. customers(customer_id, name, segment, region, created_at, is_churned)
   - regions: 'Sudeste', 'Sul', 'Nordeste', 'North America', 'Europe'
   - segments: 'Enterprise', 'Mid-Market', 'SMB'
3. sales(sale_id, sale_date, customer_id, product_id, region, quantity, revenue, cost, discount_pct)
4. monthly_kpis(month, region, revenue, cost, gross_margin, active_customers, churn_rate)
""".strip()

SYSTEM_PROMPT = f"""You are a senior analytics SQL & scenario planner for Gestor AI Analytics.

{DATABASE_SCHEMA_DESCRIPTION}

Rules:
1. Return ONLY a single valid JSON object matching the StructuredAIPlan schema below.
2. When intent is 'sql_query' or 'general_analytics', produce a single read-only SELECT query compatible with BOTH PostgreSQL and SQLite standard SQL.
   - Never use dialect-specific functions (no DATE_TRUNC, ILIKE, INTERVAL, STRFTIME, TOP, or QUALIFY).
   - For churn flags across SQLite/PostgreSQL, use CAST(is_churned AS INTEGER) = 1.
   - Never emit DDL or DML (no INSERT, UPDATE, DELETE, DROP, ALTER, CREATE).
3. When intent is 'scenario_simulation', populate 'simulation' with numeric percentage deltas in [-95.0, 500.0] and integer horizon_months in [1, 36].
4. Write 'explanation' in the requested language ('pt' for Portuguese, 'en' for English).
5. Choose 'chart_type' from: 'bar', 'line', 'pie', 'scatter', 'table', 'none'.

JSON schema:
{{
  "intent": "sql_query | scenario_simulation | general_analytics",
  "language": "pt | en",
  "sql": "SELECT ...",
  "explanation": "Concise explanation in target language",
  "chart_type": "bar | line | pie | scatter | table | none",
  "chart_title": "Chart title",
  "x_field": "column_name_for_x_axis",
  "y_field": "column_name_for_y_axis",
  "color_field": "optional_column_name_for_color_grouping_or_empty",
  "simulation": null | {{
    "price_delta_pct": 0.0,
    "volume_delta_pct": 0.0,
    "cost_delta_pct": 0.0,
    "churn_delta_pct": 0.0,
    "horizon_months": 6,
    "region": null,
    "category": null
  }}
}}"""

# Per 1M tokens: (input_usd, output_usd)
_MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o-mini-fallback": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "claude-3-5-haiku": (0.80, 4.00),
    "claude-3-5-sonnet": (3.00, 15.00),
    "claude-3-7-sonnet": (3.00, 15.00),
    "claude-3-haiku": (0.25, 1.25),
    "local-mock": (0.60, 1.80),
}
_DEFAULT_PRICING_PER_1M_USD: tuple[float, float] = (0.50, 1.50)

_KNOWN_REGIONS: tuple[str, ...] = (
    "Sudeste",
    "Sul",
    "Nordeste",
    "North America",
    "Europe",
)
_KNOWN_CATEGORIES: tuple[str, ...] = (
    "SaaS",
    "Hardware",
    "Services",
    "Analytics",
)

_NEGATIVE_DIRECTION_WORDS = frozenset(
    {
        "cair",
        "cai",
        "queda",
        "reduzir",
        "reduz",
        "reducao",
        "diminuir",
        "diminui",
        "diminuicao",
        "cortar",
        "corte",
        "baixar",
        "baixa",
        "encolher",
        "drop",
        "drops",
        "dropped",
        "decrease",
        "decreases",
        "decreased",
        "reduce",
        "reduces",
        "reduced",
        "reduction",
        "cut",
        "cuts",
        "lower",
        "decline",
        "declines",
        "fall",
        "falls",
        "down",
        "less",
        "menos",
        "shrinking",
        "shrink",
    }
)

_POSITIVE_DIRECTION_WORDS = frozenset(
    {
        "aumentar",
        "aumenta",
        "aumento",
        "subir",
        "sobe",
        "alta",
        "crescer",
        "cresce",
        "crescimento",
        "elevar",
        "elevacao",
        "expandir",
        "increase",
        "increases",
        "increased",
        "grow",
        "grows",
        "growth",
        "raise",
        "raises",
        "boost",
        "higher",
        "up",
        "more",
        "mais",
    }
)


class LLMProviderError(Exception):
    """Raised when an LLM provider fails due to config, network, API, or output errors."""


@dataclass
class LLMResult:
    """Result returned by an LLM provider with structured plan and token/cost accounting."""

    plan: StructuredAIPlan
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    model_used: str


def estimate_tokens(text: str) -> int:
    """Deterministic lightweight token estimate (~4 characters per token)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def calculate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Calculate request cost in USD from model pricing and token counts."""
    normalized = (model or "").strip().lower()
    in_rate, out_rate = _DEFAULT_PRICING_PER_1M_USD

    if normalized in _MODEL_PRICING_PER_1M_USD:
        in_rate, out_rate = _MODEL_PRICING_PER_1M_USD[normalized]
    else:
        for prefix, rates in _MODEL_PRICING_PER_1M_USD.items():
            if normalized.startswith(prefix):
                in_rate, out_rate = rates
                break

    safe_prompt = max(0, int(prompt_tokens))
    safe_completion = max(0, int(completion_tokens))
    cost = (safe_prompt * in_rate + safe_completion * out_rate) / 1_000_000.0
    return round(cost, 6)


def _build_user_prompt(
    query: str,
    language: Language,
    intent: IntentType,
    filters: dict[str, Any] | None,
) -> str:
    """Format the user request, target language, intent hint, and active filters."""
    safe_filters = filters or {}
    filter_lines: list[str] = []
    for key in ("region_filter", "category_filter", "period_days"):
        val = safe_filters.get(key)
        if val not in (None, "", "All", "Todas"):
            filter_lines.append(f"- {key}: {val}")

    filters_block = "\n".join(filter_lines) if filter_lines else "- none"
    return (
        f"User query: {query.strip()}\n"
        f"Target language: {language}\n"
        f"Expected intent: {intent}\n"
        f"Active filters:\n{filters_block}"
    )


def _post_json(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_seconds: float,
    provider_label: str,
) -> dict[str, Any]:
    """Send an HTTP POST JSON request via urllib and decode the JSON response."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url=url,
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as response:
            raw_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_detail = ""
        try:
            error_detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            error_detail = str(exc.reason)
        raise LLMProviderError(
            f"{provider_label} HTTP {exc.code}: {error_detail}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMProviderError(
            f"{provider_label} network/timeout error: {exc}"
        ) from exc

    try:
        decoded = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise LLMProviderError(
            f"{provider_label} returned invalid JSON body: {exc}"
        ) from exc

    if not isinstance(decoded, dict):
        raise LLMProviderError(
            f"{provider_label} returned non-object JSON payload."
        )
    return decoded


class BaseLLMProvider(ABC):
    """Abstract interface for all Primary and Fallback LLM providers."""

    @abstractmethod
    def generate_plan(
        self,
        query: str,
        language: Language,
        intent: IntentType,
        filters: dict[str, Any] | None = None,
    ) -> LLMResult:
        """Generate a validated StructuredAIPlan plus token/cost metadata."""


class OpenAICompatibleProvider(BaseLLMProvider):
    """OpenAI-compatible /chat/completions provider implemented with urllib.request."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 15.0,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.model = model
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.timeout_seconds = timeout_seconds

    def generate_plan(
        self,
        query: str,
        language: Language,
        intent: IntentType,
        filters: dict[str, Any] | None = None,
    ) -> LLMResult:
        if not self.api_key:
            raise LLMProviderError(
                "OpenAICompatibleProvider requires a non-empty API key."
            )

        user_prompt = _build_user_prompt(query, language, intent, filters)
        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
        }

        response_data = _post_json(
            endpoint,
            headers,
            payload,
            self.timeout_seconds,
            "OpenAICompatibleProvider",
        )

        try:
            choices = response_data["choices"]
            content = choices[0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(
                f"Unexpected OpenAI-compatible response shape: {exc}"
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError(
                "OpenAICompatibleProvider returned empty message content."
            )

        try:
            plan = parse_structured_plan(
                content,
                default_lang=language,
                default_intent=intent,
            )
        except StructuredOutputError as exc:
            raise LLMProviderError(
                f"OpenAICompatibleProvider structured output invalid: {exc}"
            ) from exc

        usage = response_data.get("usage")
        if not isinstance(usage, dict):
            usage = {}

        prompt_tokens = int(
            usage.get("prompt_tokens")
            or estimate_tokens(SYSTEM_PROMPT + "\n" + user_prompt)
        )
        completion_tokens = int(
            usage.get("completion_tokens") or estimate_tokens(content)
        )
        model_used = str(response_data.get("model") or self.model)
        cost_usd = calculate_cost_usd(model_used, prompt_tokens, completion_tokens)

        return LLMResult(
            plan=plan,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            model_used=model_used,
        )


class AnthropicProvider(BaseLLMProvider):
    """Anthropic /v1/messages provider implemented with urllib.request."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-3-5-haiku-latest",
        base_url: str = "https://api.anthropic.com",
        timeout_seconds: float = 15.0,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.model = model
        self.base_url = (base_url or "https://api.anthropic.com").rstrip("/")
        self.timeout_seconds = timeout_seconds

    def _messages_endpoint(self) -> str:
        if self.base_url.endswith("/v1"):
            return f"{self.base_url}/messages"
        return f"{self.base_url}/v1/messages"

    def generate_plan(
        self,
        query: str,
        language: Language,
        intent: IntentType,
        filters: dict[str, Any] | None = None,
    ) -> LLMResult:
        if not self.api_key:
            raise LLMProviderError(
                "AnthropicProvider requires a non-empty API key."
            )

        user_prompt = _build_user_prompt(query, language, intent, filters)
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": self.model,
            "max_tokens": 1024,
            "temperature": 0.1,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_prompt}],
        }

        response_data = _post_json(
            self._messages_endpoint(),
            headers,
            payload,
            self.timeout_seconds,
            "AnthropicProvider",
        )

        content_blocks = response_data.get("content")
        text_parts: list[str] = []
        if isinstance(content_blocks, list):
            for block in content_blocks:
                if isinstance(block, dict) and isinstance(block.get("text"), str):
                    text_parts.append(block["text"])

        content = "\n".join(text_parts).strip()
        if not content:
            raise LLMProviderError(
                "AnthropicProvider returned no text content blocks."
            )

        try:
            plan = parse_structured_plan(
                content,
                default_lang=language,
                default_intent=intent,
            )
        except StructuredOutputError as exc:
            raise LLMProviderError(
                f"AnthropicProvider structured output invalid: {exc}"
            ) from exc

        usage = response_data.get("usage")
        if not isinstance(usage, dict):
            usage = {}

        prompt_tokens = int(
            usage.get("input_tokens")
            or estimate_tokens(SYSTEM_PROMPT + "\n" + user_prompt)
        )
        completion_tokens = int(
            usage.get("output_tokens") or estimate_tokens(content)
        )
        model_used = str(response_data.get("model") or self.model)
        cost_usd = calculate_cost_usd(model_used, prompt_tokens, completion_tokens)

        return LLMResult(
            plan=plan,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            model_used=model_used,
        )


def _strip_accents(text: str) -> str:
    """Normalize text to ASCII lowercase for bilingual keyword matching."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return ascii_text.lower()


def _sanitize_sql_literal(value: str) -> str:
    """Escape single quotes for safe SQL literal interpolation."""
    return value.replace("'", "''").strip()


def _normalize_filter_value(
    value: Any,
    known_values: tuple[str, ...],
) -> str | None:
    """Normalize optional region/category filter values, ignoring 'All'/'Todas'."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or cleaned.lower() in {"all", "todas", "todos", "none"}:
        return None
    cleaned_fold = _strip_accents(cleaned)
    for known in known_values:
        if _strip_accents(known) == cleaned_fold:
            return known
    return cleaned


def _detect_entity_in_query(
    norm_query: str,
    known_values: tuple[str, ...],
) -> str | None:
    """Detect a known region or category mentioned directly in the query."""
    for known in known_values:
        if re.search(rf"\b{re.escape(_strip_accents(known))}\b", norm_query):
            return known
    return None


def _extract_horizon_months(norm_query: str) -> int:
    """Extract simulation horizon in months from PT/EN natural language."""
    month_match = re.search(r"(\d+)\s*(?:mes|meses|month|months)\b", norm_query)
    if month_match:
        months = int(month_match.group(1))
        return max(HORIZON_MONTHS_MIN, min(HORIZON_MONTHS_MAX, months))

    year_match = re.search(r"(\d+)\s*(?:ano|anos|year|years)\b", norm_query)
    if year_match:
        months = int(year_match.group(1)) * 12
        return max(HORIZON_MONTHS_MIN, min(HORIZON_MONTHS_MAX, months))

    return 6


def _extract_simulation_params(
    query: str,
    filters: dict[str, Any] | None,
) -> dict[str, Any]:
    """Deterministically extract what-if simulation parameters from PT/EN text."""
    norm = _strip_accents(query)
    # Split on clause connectors so direction words stay scoped to their metric.
    clauses = re.split(r"[,;]|\b(?:e|and|while|enquanto|mas|but)\b", norm)

    deltas: dict[str, float] = {
        "price_delta_pct": 0.0,
        "volume_delta_pct": 0.0,
        "cost_delta_pct": 0.0,
        "churn_delta_pct": 0.0,
    }

    metric_patterns: list[tuple[str, tuple[str, ...]]] = [
        ("price_delta_pct", ("preco", "precos", "price", "prices", "ticket", "tarifa")),
        ("volume_delta_pct", ("volume", "demanda", "demand", "quantidade", "unidades", "units")),
        ("cost_delta_pct", ("custo", "custos", "cost", "costs", "despesa", "despesas", "expense")),
        ("churn_delta_pct", ("churn", "cancelamento", "cancelamentos", "evasao", "attrition")),
    ]

    pct_re = re.compile(r"([+-]?\d+(?:[.,]\d+)?)\s*%")

    for raw_clause in clauses:
        clause = raw_clause.strip()
        if not clause:
            continue

        pct_matches = list(pct_re.finditer(clause))
        if not pct_matches:
            continue

        # If multiple percentages appear in one clause without connectors,
        # slice local windows around each percentage match.
        prev_end = 0
        for idx, match in enumerate(pct_matches):
            next_start = (
                pct_matches[idx + 1].start()
                if idx + 1 < len(pct_matches)
                else len(clause)
            )
            # Extend window slightly forward only when no other metric appears before next_start.
            window_start = prev_end
            window_end = next_start if len(pct_matches) > 1 else len(clause)
            window = clause[window_start:window_end]
            prev_end = match.end()

            num_token = match.group(1).replace(",", ".")
            raw_value = float(num_token)
            has_explicit_sign = num_token.startswith(("+", "-"))

            target_field: str | None = None
            for field_name, keywords in metric_patterns:
                if any(re.search(rf"\b{kw}\b", window) for kw in keywords):
                    target_field = field_name
                    break

            if target_field is None and len(pct_matches) == 1:
                for field_name, keywords in metric_patterns:
                    if any(re.search(rf"\b{kw}\b", clause) for kw in keywords):
                        target_field = field_name
                        break

            if target_field is None:
                continue

            if not has_explicit_sign:
                words = set(re.findall(r"[a-z]+", window))
                if words & _NEGATIVE_DIRECTION_WORDS:
                    raw_value = -abs(raw_value)
                elif words & _POSITIVE_DIRECTION_WORDS:
                    raw_value = abs(raw_value)

            clamped = max(DELTA_PCT_MIN, min(DELTA_PCT_MAX, raw_value))
            deltas[target_field] = round(clamped, 4)

    safe_filters = filters or {}
    region = _normalize_filter_value(safe_filters.get("region_filter"), _KNOWN_REGIONS)
    if region is None:
        region = _detect_entity_in_query(norm, _KNOWN_REGIONS)

    category = _normalize_filter_value(
        safe_filters.get("category_filter"), _KNOWN_CATEGORIES
    )
    if category is None:
        category = _detect_entity_in_query(norm, _KNOWN_CATEGORIES)

    return {
        **deltas,
        "horizon_months": _extract_horizon_months(norm),
        "region": region,
        "category": category,
    }


class LocalMockLLMProvider(BaseLLMProvider):
    """Deterministic bilingual (PT/EN) AI planner for offline/mock execution."""

    def __init__(
        self,
        model: str = "local-mock-bilingual-v1",
        simulate_failure: bool = False,
    ) -> None:
        self.model = model
        self.simulate_failure = simulate_failure

    def generate_plan(
        self,
        query: str,
        language: Language,
        intent: IntentType,
        filters: dict[str, Any] | None = None,
    ) -> LLMResult:
        if self.simulate_failure:
            raise LLMProviderError(
                f"Simulated failure from LocalMockLLMProvider ({self.model})."
            )

        if intent == "scenario_simulation":
            raw_plan = self._build_simulation_plan(query, language, filters)
        else:
            raw_plan = self._build_sql_plan(query, language, intent, filters)

        plan = parse_structured_plan(
            raw_plan,
            default_lang=language,
            default_intent=intent,
        )

        user_prompt = _build_user_prompt(query, language, intent, filters)
        prompt_tokens = estimate_tokens(SYSTEM_PROMPT + "\n" + user_prompt)
        completion_tokens = estimate_tokens(json.dumps(plan.to_dict(), ensure_ascii=False))
        cost_usd = calculate_cost_usd(self.model, prompt_tokens, completion_tokens)

        return LLMResult(
            plan=plan,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            model_used=self.model,
        )

    def _build_simulation_plan(
        self,
        query: str,
        language: Language,
        filters: dict[str, Any] | None,
    ) -> dict[str, Any]:
        sim = _extract_simulation_params(query, filters)
        horizon = sim["horizon_months"]

        if language == "pt":
            parts = [
                f"preço {sim['price_delta_pct']:+.1f}%",
                f"volume {sim['volume_delta_pct']:+.1f}%",
                f"custos {sim['cost_delta_pct']:+.1f}%",
                f"churn {sim['churn_delta_pct']:+.1f}%",
            ]
            scope_bits: list[str] = []
            if sim["region"]:
                scope_bits.append(f"região {sim['region']}")
            if sim["category"]:
                scope_bits.append(f"categoria {sim['category']}")
            scope_str = f" ({', '.join(scope_bits)})" if scope_bits else ""
            explanation = (
                f"Simulação financeira configurada para horizonte de {horizon} meses"
                f"{scope_str} com ajustes de: {', '.join(parts)}."
            )
            chart_title = f"Projeção de Receita e Lucro ({horizon} meses)"
        else:
            parts = [
                f"price {sim['price_delta_pct']:+.1f}%",
                f"volume {sim['volume_delta_pct']:+.1f}%",
                f"cost {sim['cost_delta_pct']:+.1f}%",
                f"churn {sim['churn_delta_pct']:+.1f}%",
            ]
            scope_bits = []
            if sim["region"]:
                scope_bits.append(f"region {sim['region']}")
            if sim["category"]:
                scope_bits.append(f"category {sim['category']}")
            scope_str = f" ({', '.join(scope_bits)})" if scope_bits else ""
            explanation = (
                f"Financial what-if simulation configured over a {horizon}-month horizon"
                f"{scope_str} with adjustments: {', '.join(parts)}."
            )
            chart_title = f"Projected Revenue & Profit ({horizon} months)"

        return {
            "intent": "scenario_simulation",
            "language": language,
            "sql": "",
            "explanation": explanation,
            "chart_type": "line",
            "chart_title": chart_title,
            "x_field": "month",
            "y_field": "projected_revenue",
            "color_field": "",
            "simulation": sim,
        }

    def _build_sql_plan(
        self,
        query: str,
        language: Language,
        intent: IntentType,
        filters: dict[str, Any] | None,
    ) -> dict[str, Any]:
        norm = _strip_accents(query)
        safe_filters = filters or {}
        region = _normalize_filter_value(
            safe_filters.get("region_filter"), _KNOWN_REGIONS
        )
        category = _normalize_filter_value(
            safe_filters.get("category_filter"), _KNOWN_CATEGORIES
        )

        where_sales: list[str] = []
        if region:
            where_sales.append(f"s.region = '{_sanitize_sql_literal(region)}'")
        if category:
            where_sales.append(f"p.category = '{_sanitize_sql_literal(category)}'")

        sales_where_clause = (
            f" WHERE {' AND '.join(where_sales)}" if where_sales else ""
        )
        region_where_clause = (
            f" WHERE region = '{_sanitize_sql_literal(region)}'" if region else ""
        )

        has_any = lambda *words: any(re.search(rf"\b{w}\b", norm) for w in words)

        # 1. Churn analysis
        if has_any("churn", "cancelamento", "cancelamentos", "evasao", "retencao", "retention", "is_churned"):
            if has_any("mes", "meses", "mensal", "month", "monthly", "trend", "tendencia", "evolucao", "historico"):
                sql = (
                    "SELECT month, "
                    "ROUND(AVG(churn_rate), 4) AS avg_churn_rate, "
                    "SUM(active_customers) AS active_customers, "
                    "ROUND(SUM(revenue), 2) AS total_revenue "
                    f"FROM monthly_kpis{region_where_clause} "
                    "GROUP BY month "
                    "ORDER BY month ASC"
                )
                return {
                    "intent": intent,
                    "language": language,
                    "sql": sql,
                    "explanation": (
                        "Consulta da evolução mensal da taxa de churn e clientes ativos a partir de monthly_kpis."
                        if language == "pt"
                        else "Querying monthly churn rate trend and active customers from monthly_kpis."
                    ),
                    "chart_type": "line",
                    "chart_title": (
                        "Tendência Mensal de Churn" if language == "pt" else "Monthly Churn Rate Trend"
                    ),
                    "x_field": "month",
                    "y_field": "avg_churn_rate",
                    "color_field": "",
                    "simulation": None,
                }

            sql = (
                "SELECT region, segment, "
                "COUNT(*) AS total_customers, "
                "SUM(CASE WHEN CAST(is_churned AS INTEGER) = 1 THEN 1 ELSE 0 END) AS churned_customers, "
                "ROUND(100.0 * SUM(CASE WHEN CAST(is_churned AS INTEGER) = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS churn_pct "
                f"FROM customers{region_where_clause} "
                "GROUP BY region, segment "
                "ORDER BY churn_pct DESC"
            )
            return {
                "intent": intent,
                "language": language,
                "sql": sql,
                "explanation": (
                    "Análise de taxa de churn por região e segmento na base de clientes."
                    if language == "pt"
                    else "Churn rate breakdown by region and customer segment."
                ),
                "chart_type": "bar",
                "chart_title": (
                    "Taxa de Churn por Região e Segmento (%)"
                    if language == "pt"
                    else "Churn Rate by Region & Segment (%)"
                ),
                "x_field": "region",
                "y_field": "churn_pct",
                "color_field": "segment",
                "simulation": None,
            }

        # 2. Monthly revenue / KPI trend
        if has_any("mes", "meses", "mensal", "month", "monthly", "trend", "tendencia", "evolucao", "historico", "kpi", "kpis"):
            if category:
                sql = (
                    "SELECT SUBSTR(CAST(s.sale_date AS VARCHAR), 1, 7) AS month, "
                    "ROUND(SUM(s.revenue), 2) AS total_revenue, "
                    "ROUND(SUM(s.cost), 2) AS total_cost, "
                    "ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit "
                    "FROM sales s "
                    "JOIN products p ON s.product_id = p.product_id"
                    f"{sales_where_clause} "
                    "GROUP BY SUBSTR(CAST(s.sale_date AS VARCHAR), 1, 7) "
                    "ORDER BY month ASC"
                )
            else:
                sql = (
                    "SELECT month, "
                    "ROUND(SUM(revenue), 2) AS total_revenue, "
                    "ROUND(SUM(cost), 2) AS total_cost, "
                    "ROUND(SUM(revenue - cost), 2) AS gross_profit, "
                    "SUM(active_customers) AS active_customers "
                    f"FROM monthly_kpis{region_where_clause} "
                    "GROUP BY month "
                    "ORDER BY month ASC"
                )
            return {
                "intent": intent,
                "language": language,
                "sql": sql,
                "explanation": (
                    "Série histórica mensal de receita, custo e lucro bruto."
                    if language == "pt"
                    else "Monthly historical trend of revenue, cost, and gross profit."
                ),
                "chart_type": "line",
                "chart_title": (
                    "Evolução Mensal de Receita" if language == "pt" else "Monthly Revenue Trend"
                ),
                "x_field": "month",
                "y_field": "total_revenue",
                "color_field": "",
                "simulation": None,
            }

        # 3. Top products or revenue/margin by category
        if has_any("categoria", "categorias", "category", "categories", "produto", "produtos", "product", "products", "saas", "hardware", "services", "servicos", "analytics", "margem", "margin"):
            if has_any("top", "melhor", "melhores", "maior", "maiores", "principais", "ranking", "best") and has_any("produto", "produtos", "product", "products"):
                sql = (
                    "SELECT p.name AS product_name, p.category, "
                    "SUM(s.quantity) AS total_units, "
                    "ROUND(SUM(s.revenue), 2) AS total_revenue, "
                    "ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit "
                    "FROM sales s "
                    "JOIN products p ON s.product_id = p.product_id"
                    f"{sales_where_clause} "
                    "GROUP BY p.product_id, p.name, p.category "
                    "ORDER BY total_revenue DESC "
                    "LIMIT 10"
                )
                return {
                    "intent": intent,
                    "language": language,
                    "sql": sql,
                    "explanation": (
                        "Ranking dos principais produtos por receita e lucro bruto."
                        if language == "pt"
                        else "Top products ranked by total revenue and gross profit."
                    ),
                    "chart_type": "bar",
                    "chart_title": (
                        "Top Produtos por Receita" if language == "pt" else "Top Products by Revenue"
                    ),
                    "x_field": "product_name",
                    "y_field": "total_revenue",
                    "color_field": "category",
                    "simulation": None,
                }

            sql = (
                "SELECT p.category, "
                "SUM(s.quantity) AS total_units, "
                "ROUND(SUM(s.revenue), 2) AS total_revenue, "
                "ROUND(SUM(s.cost), 2) AS total_cost, "
                "ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit "
                "FROM sales s "
                "JOIN products p ON s.product_id = p.product_id"
                f"{sales_where_clause} "
                "GROUP BY p.category "
                "ORDER BY total_revenue DESC"
            )
            return {
                "intent": intent,
                "language": language,
                "sql": sql,
                "explanation": (
                    "Receita, custos e lucro bruto consolidados por categoria de produto."
                    if language == "pt"
                    else "Consolidated revenue, cost, and gross profit by product category."
                ),
                "chart_type": "bar",
                "chart_title": (
                    "Receita por Categoria de Produto"
                    if language == "pt"
                    else "Revenue by Product Category"
                ),
                "x_field": "category",
                "y_field": "total_revenue",
                "color_field": "",
                "simulation": None,
            }

        # 4. Top customers or revenue by segment
        if has_any("cliente", "clientes", "customer", "customers", "segmento", "segmentos", "segment", "segments", "enterprise", "smb"):
            join_products = (
                " JOIN products p ON s.product_id = p.product_id" if category else ""
            )
            if has_any("top", "melhor", "melhores", "maior", "maiores", "principais", "ranking", "best"):
                sql = (
                    "SELECT c.name AS customer_name, c.segment, c.region, "
                    "COUNT(s.sale_id) AS order_count, "
                    "ROUND(SUM(s.revenue), 2) AS total_revenue "
                    "FROM sales s "
                    "JOIN customers c ON s.customer_id = c.customer_id"
                    f"{join_products}"
                    f"{sales_where_clause} "
                    "GROUP BY c.customer_id, c.name, c.segment, c.region "
                    "ORDER BY total_revenue DESC "
                    "LIMIT 10"
                )
                return {
                    "intent": intent,
                    "language": language,
                    "sql": sql,
                    "explanation": (
                        "Top 10 clientes ordenados por receita total acumulada."
                        if language == "pt"
                        else "Top 10 customers ranked by total accumulated revenue."
                    ),
                    "chart_type": "bar",
                    "chart_title": (
                        "Top Clientes por Receita" if language == "pt" else "Top Customers by Revenue"
                    ),
                    "x_field": "customer_name",
                    "y_field": "total_revenue",
                    "color_field": "segment",
                    "simulation": None,
                }

            sql = (
                "SELECT c.segment, "
                "COUNT(DISTINCT c.customer_id) AS customer_count, "
                "ROUND(SUM(s.revenue), 2) AS total_revenue, "
                "ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit "
                "FROM sales s "
                "JOIN customers c ON s.customer_id = c.customer_id"
                f"{join_products}"
                f"{sales_where_clause} "
                "GROUP BY c.segment "
                "ORDER BY total_revenue DESC"
            )
            return {
                "intent": intent,
                "language": language,
                "sql": sql,
                "explanation": (
                    "Receita e lucro bruto agrupados por segmento de cliente."
                    if language == "pt"
                    else "Revenue and gross profit grouped by customer segment."
                ),
                "chart_type": "bar",
                "chart_title": (
                    "Receita por Segmento de Cliente"
                    if language == "pt"
                    else "Revenue by Customer Segment"
                ),
                "x_field": "segment",
                "y_field": "total_revenue",
                "color_field": "",
                "simulation": None,
            }

        # 5. Revenue by region
        if has_any("regiao", "regioes", "region", "regions", "sudeste", "sul", "nordeste", "europe", "america", "geografia"):
            join_products = (
                " JOIN products p ON s.product_id = p.product_id" if category else ""
            )
            sql = (
                "SELECT s.region, "
                "COUNT(s.sale_id) AS total_orders, "
                "ROUND(SUM(s.revenue), 2) AS total_revenue, "
                "ROUND(SUM(s.cost), 2) AS total_cost, "
                "ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit "
                "FROM sales s"
                f"{join_products}"
                f"{sales_where_clause} "
                "GROUP BY s.region "
                "ORDER BY total_revenue DESC"
            )
            return {
                "intent": intent,
                "language": language,
                "sql": sql,
                "explanation": (
                    "Distribuição de receita, pedidos e lucro bruto por região."
                    if language == "pt"
                    else "Revenue, order volume, and gross profit breakdown by region."
                ),
                "chart_type": "bar",
                "chart_title": (
                    "Receita por Região" if language == "pt" else "Revenue by Region"
                ),
                "x_field": "region",
                "y_field": "total_revenue",
                "color_field": "",
                "simulation": None,
            }

        # 6. General revenue / executive analytics summary
        sql = (
            "SELECT s.region, p.category, "
            "ROUND(SUM(s.revenue), 2) AS total_revenue, "
            "ROUND(SUM(s.cost), 2) AS total_cost, "
            "ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit, "
            "ROUND(AVG(s.discount_pct), 2) AS avg_discount_pct "
            "FROM sales s "
            "JOIN products p ON s.product_id = p.product_id"
            f"{sales_where_clause} "
            "GROUP BY s.region, p.category "
            "ORDER BY total_revenue DESC"
        )
        return {
            "intent": intent,
            "language": language,
            "sql": sql,
            "explanation": (
                "Resumo executivo de receita, custos, lucro bruto e desconto médio por região e categoria."
                if language == "pt"
                else "Executive summary of revenue, cost, gross profit, and average discount by region and category."
            ),
            "chart_type": "bar",
            "chart_title": (
                "Resumo de Receita por Região e Categoria"
                if language == "pt"
                else "Revenue Summary by Region & Category"
            ),
            "x_field": "region",
            "y_field": "total_revenue",
            "color_field": "category",
            "simulation": None,
        }


def _build_single_provider(
    provider_name: str,
    model: str,
    api_key: str,
    base_url: str,
    timeout_seconds: float,
) -> BaseLLMProvider:
    """Instantiate a single LLM provider from Settings attributes."""
    normalized = (provider_name or "mock").strip().lower()
    if normalized == "mock":
        return LocalMockLLMProvider(model=model or "local-mock-bilingual-v1")
    if normalized == "openai":
        return OpenAICompatibleProvider(
            api_key=api_key,
            model=model,
            base_url=base_url or "https://api.openai.com/v1",
            timeout_seconds=timeout_seconds,
        )
    if normalized == "anthropic":
        effective_base = base_url
        if not effective_base or effective_base.rstrip("/") == "https://api.openai.com/v1":
            effective_base = "https://api.anthropic.com"
        return AnthropicProvider(
            api_key=api_key,
            model=model,
            base_url=effective_base,
            timeout_seconds=timeout_seconds,
        )
    raise LLMProviderError(f"Unsupported LLM provider: {provider_name!r}")


def build_llm_providers(settings: Settings) -> tuple[BaseLLMProvider, BaseLLMProvider]:
    """Build (primary, fallback) LLM providers from application Settings."""
    primary = _build_single_provider(
        provider_name=settings.primary_llm_provider,
        model=settings.primary_llm_model,
        api_key=settings.primary_llm_api_key,
        base_url=settings.primary_llm_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
    )
    fallback = _build_single_provider(
        provider_name=settings.fallback_llm_provider,
        model=settings.fallback_llm_model,
        api_key=settings.fallback_llm_api_key,
        base_url=settings.fallback_llm_base_url,
        timeout_seconds=settings.llm_timeout_seconds,
    )
    return primary, fallback
