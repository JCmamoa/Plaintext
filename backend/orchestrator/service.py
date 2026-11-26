"""Main backend orchestrator tying together validation, routing, cache, AI, and data/simulation."""

from __future__ import annotations

import uuid
from typing import Any

from backend.ai.llm_client import BaseLLMProvider, LLMResult, build_llm_providers
from backend.config import Settings
from backend.data.db_executor import ReadOnlyDBExecutor
from backend.data.simulator import PandasSimulationEngine
from backend.data.sql_validator import SQLValidationError, validate_readonly_sql
from backend.models import (
    ChartSpec,
    ChatRequest,
    ChatResponse,
    SimulationParameters,
    TokenCost,
)
from backend.orchestrator.language import detect_language
from backend.orchestrator.router import route_intent
from backend.resilience.cache import QueryCache
from backend.resilience.logger import get_logger, log_event
from backend.resilience.rate_limiter import (
    InputValidator,
    SessionBudgetGuard,
    SlidingWindowRateLimiter,
)
from backend.resilience.retry import ResilienceEngine


class OrchestratorService:
    """Coordinates all 4 architectural layers for bilingual analytics and what-if simulations."""

    def __init__(
        self,
        settings: Settings | None = None,
        validator: InputValidator | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        budget_guard: SessionBudgetGuard | None = None,
        cache: QueryCache | None = None,
        resilience: ResilienceEngine | None = None,
        primary_llm: BaseLLMProvider | None = None,
        fallback_llm: BaseLLMProvider | None = None,
        db_executor: ReadOnlyDBExecutor | None = None,
        simulator: PandasSimulationEngine | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.logger = get_logger("gestor.orchestrator", self.settings.log_level)

        self.validator = validator or InputValidator(settings=self.settings)
        self.rate_limiter = rate_limiter or SlidingWindowRateLimiter(
            max_requests=self.settings.rate_limit_requests,
            window_seconds=self.settings.rate_limit_window_seconds,
        )
        self.budget_guard = budget_guard or SessionBudgetGuard(
            budget_limit_usd=self.settings.session_budget_usd
        )
        self.cache = cache or QueryCache(
            redis_url=self.settings.redis_url,
            default_ttl_seconds=self.settings.cache_ttl_seconds,
        )
        self.resilience = resilience or ResilienceEngine()

        if primary_llm is not None and fallback_llm is not None:
            self.primary_llm = primary_llm
            self.fallback_llm = fallback_llm
        else:
            default_primary, default_fallback = build_llm_providers(self.settings)
            self.primary_llm = primary_llm or default_primary
            self.fallback_llm = fallback_llm or default_fallback

        self.db_executor = db_executor or ReadOnlyDBExecutor(self.settings)
        self.simulator = simulator or PandasSimulationEngine()

    def health_status(self) -> dict[str, Any]:
        """Inspect health across API, database, cache, and LLM layers."""
        db_ok = self.db_executor.ping()
        cache_ok = self.cache.ping()
        llm_mode = (
            "mock"
            if self.settings.primary_llm_provider == "mock"
            and self.settings.fallback_llm_provider == "mock"
            else "ok"
        )
        overall = "ok" if (db_ok and cache_ok) else "degraded"
        return {
            "status": overall,
            "components": {
                "api": "ok",
                "database": {
                    "status": "ok" if db_ok else "down",
                    "backend": self.db_executor.backend_name(),
                },
                "cache": {
                    "status": "ok" if cache_ok else "degraded",
                    "backend": self.cache.backend_name(),
                },
                "llm": {
                    "status": llm_mode,
                    "primary_provider": self.settings.primary_llm_provider,
                    "fallback_provider": self.settings.fallback_llm_provider,
                },
            },
        }

    def get_filter_options(self) -> dict[str, Any]:
        """Return available filter values for the UI."""
        options = self.db_executor.get_filter_options()
        options["period_days"] = [30, 90, 180, 365]
        return options

    def get_session_cost(self, session_id: str) -> dict[str, Any]:
        """Validate session_id and return cumulative session cost summary."""
        clean_session = self.validator.validate_session_id(session_id)
        return self.budget_guard.get_summary(clean_session).to_dict()

    def _build_filters_dict(self, request: ChatRequest) -> dict[str, Any]:
        filters: dict[str, Any] = {}
        if request.region_filter:
            filters["region_filter"] = request.region_filter.strip()
        if request.category_filter:
            filters["category_filter"] = request.category_filter.strip()
        if request.period_days is not None:
            filters["period_days"] = int(request.period_days)
        return filters

    def _fetch_simulation_baseline(
        self,
        params: SimulationParameters,
        filters: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], str]:
        """Fetch historical baseline rows via validated read-only SQL."""
        effective_region = params.region or filters.get("region_filter")
        effective_category = params.category or filters.get("category_filter")

        if effective_category:
            safe_cat = effective_category.replace("'", "''")
            where_parts = [f"p.category = '{safe_cat}'"]
            if effective_region:
                safe_reg = effective_region.replace("'", "''")
                where_parts.append(f"s.region = '{safe_reg}'")
            where_sql = " WHERE " + " AND ".join(where_parts)
            sql = (
                "SELECT SUBSTR(s.sale_date, 1, 7) AS month, s.region, "
                "p.category, SUM(s.revenue) AS revenue, SUM(s.cost) AS cost "
                "FROM sales s "
                "JOIN products p ON s.product_id = p.product_id"
                f"{where_sql} "
                "GROUP BY SUBSTR(s.sale_date, 1, 7), s.region, p.category "
                "ORDER BY month ASC"
            )
        else:
            where_sql = ""
            if effective_region:
                safe_reg = effective_region.replace("'", "''")
                where_sql = f" WHERE region = '{safe_reg}'"
            sql = (
                "SELECT month, region, revenue, cost, churn_rate "
                f"FROM monthly_kpis{where_sql} "
                "ORDER BY month ASC"
            )

        rows = self.db_executor.execute_select(sql)
        return rows, validate_readonly_sql(sql, max_rows=self.settings.db_max_rows)

    def _build_simulation_answer(
        self,
        base_explanation: str,
        summary: dict[str, Any],
        language: str,
    ) -> str:
        rev_impact = summary.get("revenue_impact", 0.0)
        rev_pct = summary.get("revenue_impact_pct", 0.0)
        profit_impact = summary.get("profit_impact", 0.0)
        sim_margin = summary.get("simulated_gross_margin_pct", 0.0)
        horizon = summary.get("horizon_months", 6)

        if language == "en":
            return (
                f"{base_explanation}\n\n"
                f"**{horizon}-Month Projection:** Revenue impact `{rev_impact:+,.2f}` "
                f"(`{rev_pct:+.2f}%`), profit impact `{profit_impact:+,.2f}`, "
                f"projected gross margin `{sim_margin:.2f}%`."
            )
        return (
            f"{base_explanation}\n\n"
            f"**Projeção ({horizon} meses):** Impacto na receita `{rev_impact:+,.2f}` "
            f"(`{rev_pct:+.2f}%`), impacto no lucro `{profit_impact:+,.2f}`, "
            f"margem bruta projetada `{sim_margin:.2f}%`."
        )

    def handle_chat(self, request: ChatRequest) -> ChatResponse:
        """Process an analytics chat request end-to-end across all layers."""
        request_id = str(uuid.uuid4())
        session_id, message = self.validator.validate(
            request.session_id, request.message
        )
        self.rate_limiter.check_rate_limit(session_id)
        self.budget_guard.check_budget(session_id)

        language = detect_language(message, hint=request.language_hint)
        intent = route_intent(message)
        filters = self._build_filters_dict(request)
        cache_key = self.cache.build_key(intent, language, message, filters)

        log_event(
            self.logger,
            "INFO",
            "chat_request_received",
            correlation_id=request_id,
            session_id=session_id,
            language=language,
            intent=intent,
        )

        cached_payload = self.cache.get(cache_key)
        if cached_payload is not None:
            session_summary = self.budget_guard.get_summary(session_id)
            chart_raw = cached_payload.get("chart") or {}
            chart = ChartSpec(
                chart_type=chart_raw.get("chart_type", "none"),
                title=chart_raw.get("title", ""),
                x=chart_raw.get("x", ""),
                y=chart_raw.get("y", ""),
                color=chart_raw.get("color", ""),
                data=chart_raw.get("data", []),
            )
            log_event(
                self.logger,
                "INFO",
                "chat_cache_hit",
                correlation_id=request_id,
                session_id=session_id,
                cache_backend=self.cache.backend_name(),
            )
            return ChatResponse(
                request_id=request_id,
                session_id=session_id,
                language=cached_payload.get("language", language),
                intent=cached_payload.get("intent", intent),
                answer=cached_payload.get("answer", ""),
                sql_executed=cached_payload.get("sql_executed"),
                rows=cached_payload.get("rows", []),
                simulation_summary=cached_payload.get("simulation_summary"),
                chart=chart,
                cached=True,
                cost=TokenCost(model_used="cache", cost_usd=0.0),
                session_cost=session_summary,
                warnings=list(cached_payload.get("warnings", [])),
            )

        llm_result, used_fallback, attempts = self.resilience.execute_with_fallback(
            primary_fn=lambda: self.primary_llm.generate_plan(
                message, language, intent, filters
            ),
            fallback_fn=lambda: self.fallback_llm.generate_plan(
                message, language, intent, filters
            ),
            max_retries=self.settings.llm_max_retries,
            logger=self.logger,
            correlation_id=request_id,
        )
        assert isinstance(llm_result, LLMResult)
        plan = llm_result.plan
        warnings: list[str] = []
        if used_fallback:
            warnings.append(
                "Primary LLM unavailable; response generated via fallback LLM."
                if language == "en"
                else "LLM principal indisponível; resposta gerada via LLM fallback."
            )

        sql_executed: str | None = None
        rows: list[dict[str, Any]] = []
        simulation_summary: dict[str, Any] | None = None
        answer = plan.explanation

        if plan.intent == "scenario_simulation":
            sim_params = plan.simulation or SimulationParameters()
            if not sim_params.region and filters.get("region_filter"):
                sim_params.region = filters["region_filter"]
            if not sim_params.category and filters.get("category_filter"):
                sim_params.category = filters["category_filter"]

            baseline_rows, sql_executed = self._fetch_simulation_baseline(
                sim_params, filters
            )
            sim_output = self.simulator.run_scenario(
                baseline_rows, sim_params, language=plan.language
            )
            simulation_summary = sim_output["summary"]
            rows = sim_output["monthly_projection"]
            chart_dict = sim_output["chart"]
            chart = ChartSpec(
                chart_type=chart_dict.get("chart_type", "line"),
                title=chart_dict.get("title", ""),
                x=chart_dict.get("x", "month"),
                y=chart_dict.get("y", "revenue"),
                color=chart_dict.get("color", "scenario"),
                data=chart_dict.get("data", []),
            )
            answer = self._build_simulation_answer(
                plan.explanation, simulation_summary, plan.language
            )
        else:
            if plan.sql:
                try:
                    rows = self.db_executor.execute_select(plan.sql)
                    sql_executed = validate_readonly_sql(
                        plan.sql, max_rows=self.settings.db_max_rows
                    )
                except SQLValidationError:
                    log_event(
                        self.logger,
                        "WARNING",
                        "sql_validation_rejected",
                        correlation_id=request_id,
                        sql=plan.sql,
                    )
                    raise
            chart = ChartSpec(
                chart_type=plan.chart_type if rows else "none",
                title=plan.chart_title,
                x=plan.x_field,
                y=plan.y_field,
                color=plan.color_field,
                data=rows,
            )

        token_cost = TokenCost(
            prompt_tokens=llm_result.prompt_tokens,
            completion_tokens=llm_result.completion_tokens,
            total_tokens=llm_result.prompt_tokens + llm_result.completion_tokens,
            cost_usd=llm_result.cost_usd,
            model_used=llm_result.model_used,
            used_fallback=used_fallback,
        )
        session_summary = self.budget_guard.record_cost(session_id, token_cost)

        response = ChatResponse(
            request_id=request_id,
            session_id=session_id,
            language=plan.language,
            intent=plan.intent,
            answer=answer,
            sql_executed=sql_executed,
            rows=rows,
            simulation_summary=simulation_summary,
            chart=chart,
            cached=False,
            cost=token_cost,
            session_cost=session_summary,
            warnings=warnings,
        )

        self.cache.set(
            cache_key,
            {
                "language": response.language,
                "intent": response.intent,
                "answer": response.answer,
                "sql_executed": response.sql_executed,
                "rows": response.rows,
                "simulation_summary": response.simulation_summary,
                "chart": response.chart.to_dict(),
                "warnings": response.warnings,
            },
        )

        log_event(
            self.logger,
            "INFO",
            "chat_request_completed",
            correlation_id=request_id,
            session_id=session_id,
            attempts=attempts,
            used_fallback=used_fallback,
            rows_count=len(rows),
            cost_usd=token_cost.cost_usd,
        )
        return response
