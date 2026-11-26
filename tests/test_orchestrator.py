"""Unit tests for the Orchestrator language detector and intent router."""

from __future__ import annotations

import unittest

from backend.orchestrator.language import detect_language
from backend.orchestrator.router import route_intent


class TestLanguageDetection(unittest.TestCase):
    def test_explicit_hint_overrides_text(self) -> None:
        self.assertEqual(detect_language("What were total sales?", hint="pt"), "pt")
        self.assertEqual(detect_language("Quais as vendas do mês?", hint="en"), "en")

    def test_portuguese_detection(self) -> None:
        queries = [
            "Quais foram as vendas nos últimos 3 meses por região?",
            "Qual a receita e margem por produto?",
            "Simule um aumento de 10% no preço",
            "Quanto faturamos com novos clientes?",
        ]
        for query in queries:
            with self.subTest(query=query):
                self.assertEqual(detect_language(query), "pt")

    def test_english_detection(self) -> None:
        queries = [
            "What were total sales last month by region?",
            "Show revenue and margin by product",
            "Simulate a scenario with a 10% price increase",
            "Which customers generated the highest revenue?",
        ]
        for query in queries:
            with self.subTest(query=query):
                self.assertEqual(detect_language(query), "en")

    def test_tie_breaking_rules(self) -> None:
        # Tie with Portuguese cues present (1 PT 'qual' vs 1 EN 'sales') -> 'pt'
        self.assertEqual(detect_language("Qual sales?"), "pt")
        # Tie with no cues at all -> 'en'
        self.assertEqual(detect_language("KPI 2025"), "en")
        self.assertEqual(detect_language("   "), "en")


class TestIntentRouter(unittest.TestCase):
    def test_scenario_simulation_routes_pt_and_en(self) -> None:
        prompts = [
            "Simule um aumento de 10% no preço",
            "Qual o cenário se reduzir custos em 5%?",
            "E se aumentarmos o volume de vendas?",
            "Projete o impacto de churn +2%",
            "Simulate a 15% revenue forecast",
            "What if we decrease price by -5%?",
            "Scenario analysis for +10% margin impact",
            "Show +% growth effect on customers",
            "Check -% churn sensitivity",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                self.assertEqual(route_intent(prompt), "scenario_simulation")

    def test_sql_query_routes_pt_and_en(self) -> None:
        prompts = [
            "Qual foi a receita total por região?",
            "Ranking top 5 produtos por vendas",
            "Faturamento e margem média por categoria",
            "Quantos clientes ativos temos?",
            "What is the total revenue by region?",
            "Show average margin by category",
            "Top customers and products KPI",
            "Monthly sales and churn rate",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                self.assertEqual(route_intent(prompt), "sql_query")

    def test_general_analytics_fallback(self) -> None:
        prompts = [
            "Olá, o que você consegue fazer?",
            "How should executives interpret seasonal variance?",
            "Explique boas práticas de análise de coorte",
            "",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                self.assertEqual(route_intent(prompt), "general_analytics")


if __name__ == "__main__":
    unittest.main()
