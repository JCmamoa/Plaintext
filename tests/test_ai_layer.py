"""Unit tests for the AI Layer (structured output, LLM providers, cost accounting)."""

from __future__ import annotations

import io
import json
import sqlite3
import unittest
import urllib.error
from unittest.mock import patch

from backend.ai import (
    AnthropicProvider,
    LLMProviderError,
    LLMResult,
    LocalMockLLMProvider,
    OpenAICompatibleProvider,
    StructuredOutputError,
    build_llm_providers,
    calculate_cost_usd,
    parse_structured_plan,
)
from backend.config import Settings
from backend.models import SimulationParameters, StructuredAIPlan


class _FakeHTTPResponse:
    """Minimal context-manager mock for urllib.request.urlopen."""

    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return False


class TestStructuredOutputParsing(unittest.TestCase):
    """Tests for strict StructuredAIPlan parsing and validation."""

    def test_parses_valid_json_with_markdown_code_fences(self) -> None:
        raw = """```json
        {
          "intent": "sql_query",
          "language": "pt",
          "sql": "SELECT region, SUM(revenue) AS total_revenue FROM sales GROUP BY region",
          "explanation": "Receita total agrupada por região.",
          "chart_type": "bar",
          "chart_title": "Receita por Região",
          "x_field": "region",
          "y_field": "total_revenue",
          "color_field": ""
        }
        ```"""
        plan = parse_structured_plan(raw, default_lang="en", default_intent="general_analytics")
        self.assertIsInstance(plan, StructuredAIPlan)
        self.assertEqual(plan.intent, "sql_query")
        self.assertEqual(plan.language, "pt")
        self.assertEqual(plan.chart_type, "bar")
        self.assertEqual(plan.x_field, "region")
        self.assertIsNone(plan.simulation)

    def test_parses_plain_code_fences_and_defaults_omitted_enums(self) -> None:
        raw = """```
        {
          "explanation": "Executive revenue overview.",
          "x_field": "category",
          "y_field": "total_revenue"
        }
        ```"""
        plan = parse_structured_plan(raw, default_lang="en", default_intent="general_analytics")
        self.assertEqual(plan.intent, "general_analytics")
        self.assertEqual(plan.language, "en")
        self.assertEqual(plan.chart_type, "bar")

    def test_rejects_invalid_json_and_non_dict_inputs(self) -> None:
        for bad_input in ("", "not json at all", "[1, 2, 3]", '{"intent": "sql_query"'):
            with self.assertRaises(StructuredOutputError):
                parse_structured_plan(bad_input, "pt", "sql_query")

    def test_rejects_invalid_enum_and_empty_explanation(self) -> None:
        with self.assertRaises(StructuredOutputError):
            parse_structured_plan(
                {"intent": "drop_tables", "language": "pt", "explanation": "ok"},
                "pt",
                "sql_query",
            )
        with self.assertRaises(StructuredOutputError):
            parse_structured_plan(
                {"intent": "sql_query", "language": "es", "explanation": "ok"},
                "pt",
                "sql_query",
            )
        with self.assertRaises(StructuredOutputError):
            parse_structured_plan(
                {"intent": "sql_query", "language": "en", "chart_type": "radar", "explanation": "ok"},
                "en",
                "sql_query",
            )
        with self.assertRaises(StructuredOutputError):
            parse_structured_plan(
                {"intent": "sql_query", "language": "en", "explanation": "   "},
                "en",
                "sql_query",
            )

    def test_clamps_simulation_parameters_within_bounds(self) -> None:
        raw_dict = {
            "intent": "scenario_simulation",
            "language": "en",
            "explanation": "Extreme stress test scenario.",
            "chart_type": "line",
            "simulation": {
                "price_delta_pct": 999.0,
                "volume_delta_pct": -150.0,
                "cost_delta_pct": -99.5,
                "churn_delta_pct": 650.0,
                "horizon_months": 72,
                "region": "Sudeste",
                "category": "  ",
            },
        }
        plan = parse_structured_plan(raw_dict, "en", "scenario_simulation")
        self.assertIsInstance(plan.simulation, SimulationParameters)
        assert plan.simulation is not None
        self.assertEqual(plan.simulation.price_delta_pct, 500.0)
        self.assertEqual(plan.simulation.volume_delta_pct, -95.0)
        self.assertEqual(plan.simulation.cost_delta_pct, -95.0)
        self.assertEqual(plan.simulation.churn_delta_pct, 500.0)
        self.assertEqual(plan.simulation.horizon_months, 36)
        self.assertEqual(plan.simulation.region, "Sudeste")
        self.assertIsNone(plan.simulation.category)

        # Lower bound horizon clamp and bool rejection
        plan_low = parse_structured_plan(
            {
                "intent": "scenario_simulation",
                "language": "pt",
                "explanation": "Horizonte mínimo.",
                "simulation": {"horizon_months": 0},
            },
            "pt",
            "scenario_simulation",
        )
        assert plan_low.simulation is not None
        self.assertEqual(plan_low.simulation.horizon_months, 1)

        with self.assertRaises(StructuredOutputError):
            parse_structured_plan(
                {
                    "intent": "scenario_simulation",
                    "language": "pt",
                    "explanation": "Invalid bool.",
                    "simulation": {"price_delta_pct": True},
                },
                "pt",
                "scenario_simulation",
            )


class TestLocalMockLLMProvider(unittest.TestCase):
    """Tests for deterministic bilingual LocalMockLLMProvider and SQL compatibility."""

    def setUp(self) -> None:
        self.provider = LocalMockLLMProvider()
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(
            """
            CREATE TABLE products (
                product_id INTEGER PRIMARY KEY,
                sku TEXT,
                name TEXT,
                category TEXT,
                unit_price REAL,
                unit_cost REAL
            );
            CREATE TABLE customers (
                customer_id INTEGER PRIMARY KEY,
                name TEXT,
                segment TEXT,
                region TEXT,
                created_at TEXT,
                is_churned INTEGER
            );
            CREATE TABLE sales (
                sale_id INTEGER PRIMARY KEY,
                sale_date TEXT,
                customer_id INTEGER,
                product_id INTEGER,
                region TEXT,
                quantity INTEGER,
                revenue REAL,
                cost REAL,
                discount_pct REAL
            );
            CREATE TABLE monthly_kpis (
                month TEXT,
                region TEXT,
                revenue REAL,
                cost REAL,
                gross_margin REAL,
                active_customers INTEGER,
                churn_rate REAL
            );
            INSERT INTO products VALUES (1, 'SKU-1', 'Core SaaS', 'SaaS', 100.0, 20.0);
            INSERT INTO customers VALUES (1, 'Acme Corp', 'Enterprise', 'Sudeste', '2025-01-01', 0);
            INSERT INTO customers VALUES (2, 'Beta Ltd', 'SMB', 'Sul', '2025-02-01', 1);
            INSERT INTO sales VALUES (1, '2025-03-10', 1, 1, 'Sudeste', 2, 200.0, 40.0, 0.0);
            INSERT INTO monthly_kpis VALUES ('2025-03', 'Sudeste', 200.0, 40.0, 0.8, 1, 0.05);
            """
        )

    def tearDown(self) -> None:
        self.conn.close()

    def _assert_sql_executable(self, sql: str) -> None:
        self.assertTrue(sql.upper().startswith("SELECT"))
        rows = self.conn.execute(sql).fetchall()
        self.assertIsInstance(rows, list)

    def test_pt_and_en_sql_queries_with_filters(self) -> None:
        cases = [
            ("pt", "Qual a receita por região?", {"region_filter": "Sudeste"}),
            ("en", "Show revenue and margin by category", {"category_filter": "SaaS"}),
            ("pt", "Evolução mensal da receita", {"region_filter": "All"}),
            ("en", "Top customers by revenue", {"region_filter": "Sudeste", "category_filter": "SaaS"}),
            ("pt", "Análise de churn por segmento", {}),
            ("en", "Top products ranking", {}),
            ("pt", "Resumo geral de vendas", {}),
        ]
        for lang, query, filters in cases:
            res = self.provider.generate_plan(query, lang, "sql_query", filters)
            self.assertIsInstance(res, LLMResult)
            self.assertEqual(res.plan.language, lang)
            self.assertGreater(res.prompt_tokens, 0)
            self.assertGreater(res.completion_tokens, 0)
            self.assertGreater(res.cost_usd, 0.0)
            self._assert_sql_executable(res.plan.sql)

        # Verify filter clauses are applied when non-'All'
        filtered = self.provider.generate_plan(
            "Receita por categoria",
            "pt",
            "sql_query",
            {"region_filter": "Sudeste", "category_filter": "SaaS"},
        )
        self.assertIn("s.region = 'Sudeste'", filtered.plan.sql)
        self.assertIn("p.category = 'SaaS'", filtered.plan.sql)

    def test_pt_simulation_parameter_extraction(self) -> None:
        res = self.provider.generate_plan(
            "E se aumentar preço em 10% e volume cair 5% e reduzir custos em 8% em 12 meses?",
            "pt",
            "scenario_simulation",
            {"region_filter": "Sul"},
        )
        sim = res.plan.simulation
        self.assertIsNotNone(sim)
        assert sim is not None
        self.assertEqual(sim.price_delta_pct, 10.0)
        self.assertEqual(sim.volume_delta_pct, -5.0)
        self.assertEqual(sim.cost_delta_pct, -8.0)
        self.assertEqual(sim.horizon_months, 12)
        self.assertEqual(sim.region, "Sul")
        self.assertEqual(res.plan.chart_type, "line")
        self.assertIn("12 meses", res.plan.explanation)

    def test_en_simulation_parameter_extraction(self) -> None:
        res = self.provider.generate_plan(
            "What if we increase price by 15%, drop churn by 2.5% over 1 year for SaaS?",
            "en",
            "scenario_simulation",
            {},
        )
        sim = res.plan.simulation
        self.assertIsNotNone(sim)
        assert sim is not None
        self.assertEqual(sim.price_delta_pct, 15.0)
        self.assertEqual(sim.churn_delta_pct, -2.5)
        self.assertEqual(sim.horizon_months, 12)
        self.assertEqual(sim.category, "SaaS")
        self.assertIn("12-month", res.plan.explanation)

    def test_simulate_failure_flag(self) -> None:
        failing = LocalMockLLMProvider(simulate_failure=True)
        with self.assertRaises(LLMProviderError):
            failing.generate_plan("Receita por região", "pt", "sql_query", {})


class TestRemoteProvidersAndFactory(unittest.TestCase):
    """Tests for OpenAI-compatible, Anthropic, cost accounting, and factory."""

    def test_openai_provider_requires_api_key(self) -> None:
        provider = OpenAICompatibleProvider(api_key="", model="gpt-4o-mini")
        with self.assertRaises(LLMProviderError):
            provider.generate_plan("Total revenue", "en", "sql_query", {})

    def test_anthropic_provider_requires_api_key(self) -> None:
        provider = AnthropicProvider(api_key="  ", model="claude-3-5-haiku-latest")
        with self.assertRaises(LLMProviderError):
            provider.generate_plan("Total revenue", "en", "sql_query", {})

    @patch("urllib.request.urlopen")
    def test_openai_provider_success_and_cost_accounting(self, mock_urlopen) -> None:
        plan_json = json.dumps(
            {
                "intent": "sql_query",
                "language": "en",
                "sql": "SELECT region, SUM(revenue) AS total_revenue FROM sales GROUP BY region",
                "explanation": "Revenue grouped by region.",
                "chart_type": "bar",
                "chart_title": "Revenue by Region",
                "x_field": "region",
                "y_field": "total_revenue",
            }
        )
        mock_urlopen.return_value = _FakeHTTPResponse(
            {
                "model": "gpt-4o-mini",
                "choices": [{"message": {"content": plan_json}}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
            }
        )

        provider = OpenAICompatibleProvider(api_key="test-key", model="gpt-4o-mini")
        result = provider.generate_plan("Revenue by region", "en", "sql_query", {})

        self.assertEqual(result.prompt_tokens, 1000)
        self.assertEqual(result.completion_tokens, 500)
        self.assertEqual(
            result.cost_usd,
            calculate_cost_usd("gpt-4o-mini", 1000, 500),
        )
        self.assertEqual(result.model_used, "gpt-4o-mini")
        self.assertEqual(result.plan.x_field, "region")

    @patch("urllib.request.urlopen")
    def test_openai_provider_http_error_raises_provider_error(self, mock_urlopen) -> None:
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://api.openai.com/v1/chat/completions",
            code=429,
            msg="Too Many Requests",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"error": "rate limit"}'),
        )
        provider = OpenAICompatibleProvider(api_key="test-key", model="gpt-4o-mini")
        with self.assertRaises(LLMProviderError) as ctx:
            provider.generate_plan("Revenue by region", "en", "sql_query", {})
        self.assertIn("429", str(ctx.exception))

    @patch("urllib.request.urlopen")
    def test_anthropic_provider_success(self, mock_urlopen) -> None:
        plan_json = json.dumps(
            {
                "intent": "scenario_simulation",
                "language": "pt",
                "explanation": "Simulação com aumento de 5% no preço.",
                "chart_type": "line",
                "chart_title": "Simulação",
                "x_field": "month",
                "y_field": "projected_revenue",
                "simulation": {"price_delta_pct": 5.0, "horizon_months": 6},
            }
        )
        mock_urlopen.return_value = _FakeHTTPResponse(
            {
                "model": "claude-3-5-haiku-latest",
                "content": [{"type": "text", "text": plan_json}],
                "usage": {"input_tokens": 800, "output_tokens": 200},
            }
        )
        provider = AnthropicProvider(api_key="ant-key", model="claude-3-5-haiku-latest")
        result = provider.generate_plan("Aumentar preço 5%", "pt", "scenario_simulation", {})
        self.assertEqual(result.prompt_tokens, 800)
        self.assertEqual(result.completion_tokens, 200)
        self.assertEqual(result.plan.simulation.price_delta_pct, 5.0)  # type: ignore[union-attr]

    def test_build_llm_providers_from_settings(self) -> None:
        default_settings = Settings()
        primary, fallback = build_llm_providers(default_settings)
        self.assertIsInstance(primary, LocalMockLLMProvider)
        self.assertIsInstance(fallback, LocalMockLLMProvider)

        custom_settings = Settings(
            primary_llm_provider="openai",
            primary_llm_api_key="sk-primary",
            primary_llm_model="gpt-4o-mini",
            fallback_llm_provider="anthropic",
            fallback_llm_api_key="sk-ant",
            fallback_llm_model="claude-3-5-haiku-latest",
            fallback_llm_base_url="https://api.openai.com/v1",
        )
        primary_c, fallback_c = build_llm_providers(custom_settings)
        self.assertIsInstance(primary_c, OpenAICompatibleProvider)
        self.assertIsInstance(fallback_c, AnthropicProvider)
        assert isinstance(fallback_c, AnthropicProvider)
        self.assertEqual(fallback_c.base_url, "https://api.anthropic.com")

        bad_settings = Settings(primary_llm_provider="unknown_vendor")
        with self.assertRaises(LLMProviderError):
            build_llm_providers(bad_settings)


if __name__ == "__main__":
    unittest.main()
