"""End-to-end integration tests across all 4 layers (API, Orchestrator, AI, Data/Simulation)."""

from __future__ import annotations

import os
import tempfile
import unittest

from backend.ai.llm_client import LocalMockLLMProvider
from backend.app import BackendAPIHandler
from backend.config import Settings
from backend.models import ChatRequest
from backend.orchestrator.service import OrchestratorService


class TestEndToEndPlatform(unittest.TestCase):
    """Exercise full pipeline with real SQLite read-only DB and in-memory cache."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmp_dir.name, "test_e2e.db")
        self.settings = Settings(
            sqlite_path=self.db_path,
            rate_limit_requests=5,
            rate_limit_window_seconds=60,
            session_budget_usd=0.01,
            llm_max_retries=1,
        )
        self.service = OrchestratorService(settings=self.settings)
        self.handler = BackendAPIHandler(service=self.service)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_health_and_filters_endpoints(self) -> None:
        health = self.handler.health()
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.body["status"], "ok")
        self.assertEqual(health.body["components"]["database"]["backend"], "sqlite")
        self.assertEqual(health.body["components"]["cache"]["backend"], "memory")

        filters = self.handler.filters()
        self.assertEqual(filters.status_code, 200)
        self.assertIn("Sudeste", filters.body["regions"])
        self.assertIn("SaaS", filters.body["categories"])
        self.assertEqual(filters.body["period_days"], [30, 90, 180, 365])

    def test_bilingual_sql_query_and_cache_hit(self) -> None:
        res_pt = self.handler.chat(
            {
                "session_id": "sess-pt-1",
                "message": "Qual a receita total por região?",
                "region_filter": "Sudeste",
            }
        )
        self.assertEqual(res_pt.status_code, 200)
        self.assertEqual(res_pt.body["language"], "pt")
        self.assertEqual(res_pt.body["intent"], "sql_query")
        self.assertFalse(res_pt.body["cached"])
        self.assertTrue(len(res_pt.body["rows"]) >= 1)
        self.assertIn("SELECT", res_pt.body["sql_executed"])
        self.assertGreater(res_pt.body["cost"]["cost_usd"], 0.0)

        # Second identical call hits cache with $0 cost
        res_cached = self.handler.chat(
            {
                "session_id": "sess-pt-1",
                "message": "Qual a receita total por região?",
                "region_filter": "Sudeste",
            }
        )
        self.assertEqual(res_cached.status_code, 200)
        self.assertTrue(res_cached.body["cached"])
        self.assertEqual(res_cached.body["cost"]["cost_usd"], 0.0)

        # English query
        res_en = self.handler.chat(
            {
                "session_id": "sess-en-1",
                "message": "Show top products by revenue and margin",
                "category_filter": "SaaS",
            }
        )
        self.assertEqual(res_en.status_code, 200)
        self.assertEqual(res_en.body["language"], "en")
        self.assertTrue(len(res_en.body["rows"]) >= 1)

    def test_scenario_simulation_end_to_end(self) -> None:
        res = self.handler.chat(
            {
                "session_id": "sess-sim-1",
                "message": "Simule aumentar preço em 10% e reduzir custos em 5% nos próximos 6 meses",
            }
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.body["intent"], "scenario_simulation")
        self.assertIsNotNone(res.body["simulation_summary"])
        self.assertEqual(res.body["simulation_summary"]["horizon_months"], 6)
        self.assertGreater(res.body["simulation_summary"]["revenue_impact"], 0.0)
        self.assertEqual(res.body["chart"]["chart_type"], "line")
        self.assertEqual(len(res.body["rows"]), 6)

    def test_primary_llm_failure_uses_fallback(self) -> None:
        failing_primary = LocalMockLLMProvider(model="broken-primary", simulate_failure=True)
        working_fallback = LocalMockLLMProvider(model="healthy-fallback", simulate_failure=False)
        svc = OrchestratorService(
            settings=self.settings,
            primary_llm=failing_primary,
            fallback_llm=working_fallback,
        )
        resp = svc.handle_chat(
            ChatRequest(session_id="sess-fb-1", message="What is monthly revenue trend?")
        )
        self.assertTrue(resp.cost.used_fallback)
        self.assertEqual(resp.cost.model_used, "healthy-fallback")
        self.assertTrue(len(resp.warnings) >= 1)
        self.assertTrue(len(resp.rows) >= 1)

    def test_rate_limit_and_budget_guard_and_validation(self) -> None:
        # Invalid session_id -> 400
        bad = self.handler.chat({"session_id": "bad id!", "message": "vendas"})
        self.assertEqual(bad.status_code, 400)

        # Exceed rate limit (limit=5) -> 429 on 6th call
        for idx in range(5):
            ok = self.handler.chat(
                {"session_id": "sess-rl", "message": f"Receita por região {idx}"}
            )
            self.assertEqual(ok.status_code, 200)
        limited = self.handler.chat({"session_id": "sess-rl", "message": "Receita por região 6"})
        self.assertEqual(limited.status_code, 429)

        # Exceed budget (budget=0.0001) -> 402 on 2nd call
        tight_settings = Settings(
            sqlite_path=self.db_path,
            session_budget_usd=0.0001,
        )
        tight_handler = BackendAPIHandler(OrchestratorService(settings=tight_settings))
        first = tight_handler.chat({"session_id": "sess-b", "message": "Vendas por categoria"})
        self.assertEqual(first.status_code, 200)
        second = tight_handler.chat({"session_id": "sess-b", "message": "Top clientes"})
        self.assertEqual(second.status_code, 402)

        cost_resp = tight_handler.session_cost("sess-b")
        self.assertEqual(cost_resp.status_code, 200)
        self.assertEqual(cost_resp.body["total_requests"], 1)


if __name__ == "__main__":
    unittest.main()
