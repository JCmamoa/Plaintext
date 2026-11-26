"""Unit tests for SQL validation, read-only DB execution, seeding, and simulation."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.config import Settings
from backend.data.db_executor import ReadOnlyDBExecutor
from backend.data.simulator import PandasSimulationEngine
from backend.data.sql_validator import SQLValidationError, validate_readonly_sql
from backend.models import SimulationParameters
from db.seed_sqlite import ensure_sqlite_db


class TestSQLValidator(unittest.TestCase):
    """Tests for strict Read-Only SQL validation."""

    def test_valid_select_appends_limit_and_strips_semicolon(self) -> None:
        sql = "SELECT product_id, name FROM products WHERE category = 'SaaS';"
        validated = validate_readonly_sql(sql, max_rows=500)
        self.assertEqual(
            validated,
            "SELECT product_id, name FROM products WHERE category = 'SaaS' LIMIT 500",
        )

    def test_preserves_smaller_limit_and_caps_larger_limit(self) -> None:
        small = validate_readonly_sql("SELECT * FROM sales LIMIT 25", max_rows=500)
        self.assertTrue(small.endswith("LIMIT 25"))

        large = validate_readonly_sql("SELECT * FROM sales LIMIT 2500", max_rows=500)
        self.assertTrue(large.endswith("LIMIT 500"))

        limit_all = validate_readonly_sql("SELECT * FROM sales LIMIT ALL", max_rows=200)
        self.assertTrue(limit_all.endswith("LIMIT 200"))

    def test_valid_with_cte_and_joins_and_extract(self) -> None:
        sql = """
        WITH regional AS (
            SELECT s.region, SUM(s.revenue) AS total_rev
            FROM sales s
            JOIN products p ON s.product_id = p.product_id
            WHERE SUBSTRING(s.sale_date FROM 1 FOR 4) = '2026'
            GROUP BY s.region
            LIMIT 10
        )
        SELECT r.region, r.total_rev
        FROM regional r
        ORDER BY r.total_rev DESC
        """
        validated = validate_readonly_sql(sql, max_rows=500)
        self.assertTrue(validated.endswith("LIMIT 500"))

    def test_allows_forbidden_words_inside_string_literals(self) -> None:
        sql = "SELECT * FROM products WHERE name != 'DROP TABLE' LIMIT 10"
        validated = validate_readonly_sql(sql, max_rows=500)
        self.assertIn("'DROP TABLE'", validated)

    def test_blocks_ddl_dml_and_dangerous_keywords(self) -> None:
        bad_queries = [
            "DROP TABLE sales",
            "DELETE FROM sales WHERE sale_id = 1",
            "INSERT INTO products VALUES (99, 'X', 'Y', 'SaaS', 1, 1)",
            "UPDATE customers SET is_churned = 1",
            "ALTER TABLE sales ADD COLUMN hack TEXT",
            "CREATE TABLE evil (id INT)",
            "TRUNCATE TABLE monthly_kpis",
            "REPLACE INTO products VALUES (1, 'a', 'b', 'c', 1, 1)",
            "GRANT ALL ON sales TO PUBLIC",
            "REVOKE SELECT ON sales FROM analytics_readonly",
            "PRAGMA table_info(sales)",
            "ATTACH DATABASE '/tmp/evil.db' AS evil",
            "VACUUM",
            "COPY sales TO '/tmp/sales.csv'",
            "SELECT pg_sleep(10) FROM products",
            "SELECT pg_terminate_backend(123) FROM products",
            "SELECT * FROM dblink('dbname=test', 'SELECT 1')",
            "SELECT lo_import('/etc/passwd')",
            "SELECT * INTO OUTFILE '/tmp/out.txt' FROM sales",
            "WITH x AS (SELECT 1 FROM sales) DELETE FROM sales",
        ]
        for query in bad_queries:
            with self.subTest(query=query):
                with self.assertRaises(SQLValidationError):
                    validate_readonly_sql(query)

    def test_blocks_comments_and_multistatements_and_empty(self) -> None:
        invalid = [
            "",
            "   ",
            "SELECT * FROM products -- comment",
            "SELECT * FROM products /* block */",
            "SELECT * FROM products; DROP TABLE sales",
            "SELECT 1; SELECT 2",
        ]
        for query in invalid:
            with self.subTest(query=query):
                with self.assertRaises(SQLValidationError):
                    validate_readonly_sql(query)

    def test_blocks_unknown_tables(self) -> None:
        invalid_tables = [
            "SELECT * FROM sqlite_master",
            "SELECT * FROM pg_catalog.pg_tables",
            "SELECT * FROM information_schema.tables",
            "SELECT * FROM products JOIN secret_users ON 1=1",
            "SELECT * FROM products, secret_users",
            "SELECT * FROM products WHERE product_id IN (SELECT id FROM hidden_tbl)",
        ]
        for query in invalid_tables:
            with self.subTest(query=query):
                with self.assertRaises(SQLValidationError):
                    validate_readonly_sql(query)


class TestReadOnlyDBExecutor(unittest.TestCase):
    """Tests for SQLite seeding and strict read-only database execution."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmp_dir.name) / "test_analytics.db")
        self.settings = Settings(sqlite_path=self.db_path, db_max_rows=500)
        self.executor = ReadOnlyDBExecutor(self.settings)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_seeding_is_idempotent_and_populated(self) -> None:
        ensure_sqlite_db(self.db_path)
        products = self.executor.execute_select("SELECT COUNT(*) AS cnt FROM products")
        customers = self.executor.execute_select("SELECT COUNT(*) AS cnt FROM customers")
        sales = self.executor.execute_select("SELECT COUNT(*) AS cnt FROM sales")
        kpis = self.executor.execute_select("SELECT COUNT(*) AS cnt FROM monthly_kpis")

        self.assertEqual(products[0]["cnt"], 12)
        self.assertEqual(customers[0]["cnt"], 25)
        self.assertEqual(sales[0]["cnt"], 300)
        self.assertEqual(kpis[0]["cnt"], 60)

    def test_executor_metadata_and_filter_options(self) -> None:
        self.assertEqual(self.executor.backend_name(), "sqlite")
        self.assertTrue(self.executor.ping())

        options = self.executor.get_filter_options()
        self.assertEqual(
            options["regions"],
            ["Europe", "Nordeste", "North America", "Sudeste", "Sul"],
        )
        self.assertEqual(
            options["categories"],
            ["Analytics", "Hardware", "SaaS", "Services"],
        )
        self.assertEqual(options["segments"], ["Enterprise", "Mid-Market", "SMB"])
        self.assertEqual(len(options["months"]), 12)
        self.assertEqual(options["months"][0], "2026-01")
        self.assertEqual(options["months"][-1], "2026-12")

    def test_executor_blocks_mutation_via_validator_and_sqlite_ro_mode(self) -> None:
        with self.assertRaises(SQLValidationError):
            self.executor.execute_select("DELETE FROM sales")

        conn = self.executor._connect_sqlite_readonly()
        try:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM products WHERE product_id = 1")
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("CREATE TABLE hacked (id INTEGER)")
        finally:
            conn.close()

    def test_postgres_options_when_psycopg_available(self) -> None:
        mock_psycopg = MagicMock()
        mock_conn = MagicMock()
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [{"ok": 1}]
        mock_conn.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        mock_psycopg.connect.return_value = mock_conn

        pg_settings = Settings(
            database_url="postgresql://analytics_readonly:pass@localhost:5432/gestor",
            db_query_timeout_ms=4000,
            db_max_rows=250,
        )
        with patch("backend.data.db_executor.psycopg", mock_psycopg):
            pg_exec = ReadOnlyDBExecutor(pg_settings)
            self.assertEqual(pg_exec.backend_name(), "postgresql")
            rows = pg_exec.execute_select("SELECT 1 AS ok")
            self.assertEqual(rows, [{"ok": 1}])
            mock_psycopg.connect.assert_called_once()
            _, kwargs = mock_psycopg.connect.call_args
            self.assertIn("default_transaction_read_only=on", kwargs["options"])
            self.assertIn("statement_timeout=4000", kwargs["options"])


class TestPandasSimulationEngine(unittest.TestCase):
    """Tests for the what-if scenario simulation engine."""

    def setUp(self) -> None:
        self.engine = PandasSimulationEngine()
        self.baseline_rows = [
            {
                "month": "2026-10",
                "region": "Sudeste",
                "revenue": 100000.0,
                "cost": 40000.0,
                "churn_rate": 0.03,
            },
            {
                "month": "2026-11",
                "region": "Sudeste",
                "revenue": 100000.0,
                "cost": 40000.0,
                "churn_rate": 0.03,
            },
            {
                "month": "2026-12",
                "region": "Sudeste",
                "revenue": 100000.0,
                "cost": 40000.0,
                "churn_rate": 0.03,
            },
        ]

    def test_price_up_volume_down_cost_down_math_pt_and_en(self) -> None:
        params = SimulationParameters(
            price_delta_pct=10.0,
            volume_delta_pct=-5.0,
            cost_delta_pct=-5.0,
            churn_delta_pct=0.0,
            horizon_months=6,
        )
        result_pt = self.engine.run_scenario(self.baseline_rows, params, language="pt")
        summary = result_pt["summary"]

        # Expected monthly:
        # base_rev = 100000, sim_rev = 100000 * 1.10 * 0.95 = 104500
        # base_cost = 40000, sim_cost = 40000 * 0.95 * 0.95 = 36100
        # base_profit = 60000, sim_profit = 68400
        self.assertEqual(summary["horizon_months"], 6)
        self.assertAlmostEqual(summary["baseline_total_revenue"], 600000.0, places=2)
        self.assertAlmostEqual(summary["simulated_total_revenue"], 627000.0, places=2)
        self.assertAlmostEqual(summary["baseline_total_cost"], 240000.0, places=2)
        self.assertAlmostEqual(summary["simulated_total_cost"], 216600.0, places=2)
        self.assertAlmostEqual(summary["baseline_total_profit"], 360000.0, places=2)
        self.assertAlmostEqual(summary["simulated_total_profit"], 410400.0, places=2)
        self.assertAlmostEqual(summary["profit_impact"], 50400.0, places=2)
        self.assertAlmostEqual(summary["cumulative_impact"], 50400.0, places=2)
        self.assertAlmostEqual(summary["baseline_gross_margin_pct"], 60.0, places=2)
        self.assertAlmostEqual(summary["simulated_gross_margin_pct"], 65.45, places=2)

        projection = result_pt["monthly_projection"]
        self.assertEqual(len(projection), 6)
        self.assertEqual(projection[0]["month"], "2027-01")
        self.assertEqual(projection[-1]["month"], "2027-06")
        self.assertAlmostEqual(projection[-1]["cumulative_profit_delta"], 50400.0, places=2)

        chart_pt = result_pt["chart"]
        self.assertEqual(chart_pt["chart_type"], "line")
        self.assertIn("Simulação", chart_pt["title"])
        scenarios_pt = {row["scenario"] for row in chart_pt["data"]}
        self.assertEqual(scenarios_pt, {"Base", "Simulado"})

        result_en = self.engine.run_scenario(self.baseline_rows, params, language="en")
        chart_en = result_en["chart"]
        self.assertIn("Scenario Simulation", chart_en["title"])
        scenarios_en = {row["scenario"] for row in chart_en["data"]}
        self.assertEqual(scenarios_en, {"Baseline", "Simulated"})

    def test_churn_delta_compounds_over_horizon(self) -> None:
        higher_churn = SimulationParameters(churn_delta_pct=50.0, horizon_months=4)
        res = self.engine.run_scenario(self.baseline_rows, higher_churn, language="en")
        proj = res["monthly_projection"]
        # Revenue should decline monotonically month-over-month as churn rises
        revs = [row["simulated_revenue"] for row in proj]
        self.assertEqual(revs, sorted(revs, reverse=True))
        self.assertLess(revs[-1], revs[0])
        self.assertLess(res["summary"]["profit_impact"], 0.0)

    def test_region_filter_and_empty_rows_handled_gracefully(self) -> None:
        multi_region = self.baseline_rows + [
            {
                "month": "2026-12",
                "region": "Sul",
                "revenue": 50000.0,
                "cost": 20000.0,
                "churn_rate": 0.02,
            }
        ]
        res = self.engine.run_scenario(
            multi_region,
            SimulationParameters(region="Sul", price_delta_pct=10.0, horizon_months=2),
            language="pt",
        )
        self.assertAlmostEqual(res["summary"]["baseline_total_revenue"], 100000.0, places=2)
        self.assertAlmostEqual(res["summary"]["simulated_total_revenue"], 110000.0, places=2)

        empty_res = self.engine.run_scenario([], SimulationParameters(horizon_months=3))
        self.assertEqual(empty_res["summary"]["baseline_total_revenue"], 0.0)
        self.assertEqual(len(empty_res["monthly_projection"]), 3)


if __name__ == "__main__":
    unittest.main()
