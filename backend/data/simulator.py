"""What-if scenario simulation engine using Pandas with pure-Python fallback."""

from __future__ import annotations

import re
from typing import Any

from backend.models import ChartSpec, Language, SimulationParameters

try:
    import pandas as pd

    _HAS_PANDAS = True
except ImportError:  # pragma: no cover - fallback exercised in environments without pandas
    pd = None  # type: ignore[assignment]
    _HAS_PANDAS = False

_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_DEFAULT_CHURN_RATE = 0.03


def _advance_month(month_str: str | None, offset: int) -> str:
    """Return YYYY-MM advanced by `offset` months, or `M+<offset>` fallback."""
    if month_str:
        match = _MONTH_RE.match(month_str.strip())
        if match:
            year = int(match.group(1))
            month = int(match.group(2))
            total_months = (year * 12 + (month - 1)) + offset
            new_year, new_month_zero = divmod(total_months, 12)
            return f"{new_year:04d}-{new_month_zero + 1:02d}"
    return f"M+{offset}"


def _build_chart_spec(
    projection: list[dict[str, Any]],
    horizon: int,
    language: Language,
) -> dict[str, Any]:
    if language == "en":
        title = f"Scenario Simulation ({horizon} months): Baseline vs. Simulated Revenue"
        baseline_label = "Baseline"
        simulated_label = "Simulated"
    else:
        title = f"Simulação ({horizon} meses): Receita Base vs. Simulada"
        baseline_label = "Base"
        simulated_label = "Simulado"

    chart_rows: list[dict[str, Any]] = []
    for row in projection:
        chart_rows.append(
            {
                "month": row["month"],
                "scenario": baseline_label,
                "revenue": row["baseline_revenue"],
                "cost": row["baseline_cost"],
                "profit": row["baseline_profit"],
                "margin_pct": row["baseline_margin_pct"],
            }
        )
        chart_rows.append(
            {
                "month": row["month"],
                "scenario": simulated_label,
                "revenue": row["simulated_revenue"],
                "cost": row["simulated_cost"],
                "profit": row["simulated_profit"],
                "margin_pct": row["simulated_margin_pct"],
            }
        )

    return ChartSpec(
        chart_type="line",
        title=title,
        x="month",
        y="revenue",
        color="scenario",
        data=chart_rows,
    ).to_dict()


class PandasSimulationEngine:
    """Projects baseline vs. simulated financial KPIs across a multi-month horizon."""

    def __init__(self, use_pandas: bool | None = None) -> None:
        self.use_pandas = _HAS_PANDAS if use_pandas is None else (use_pandas and _HAS_PANDAS)

    def _compute_baseline_pandas(
        self,
        baseline_rows: list[dict[str, Any]],
        params: SimulationParameters,
    ) -> tuple[float, float, float, str | None]:
        df = pd.DataFrame(baseline_rows)
        if df.empty:
            return 0.0, 0.0, _DEFAULT_CHURN_RATE, None

        if params.region and "region" in df.columns:
            target_region = params.region.strip().lower()
            df = df[df["region"].astype(str).str.strip().str.lower() == target_region]

        if params.category and "category" in df.columns:
            target_cat = params.category.strip().lower()
            df = df[df["category"].astype(str).str.strip().str.lower() == target_cat]

        if df.empty:
            return 0.0, 0.0, _DEFAULT_CHURN_RATE, None

        if "month" in df.columns and df["month"].notna().any():
            df = df.copy()
            df["_period"] = df["month"].astype(str).str.slice(0, 7)
        elif "sale_date" in df.columns and df["sale_date"].notna().any():
            df = df.copy()
            df["_period"] = df["sale_date"].astype(str).str.slice(0, 7)
        else:
            df = df.copy()
            df["_period"] = "baseline"

        df["revenue"] = pd.to_numeric(df.get("revenue", 0.0), errors="coerce").fillna(0.0)
        df["cost"] = pd.to_numeric(df.get("cost", 0.0), errors="coerce").fillna(0.0)

        grouped = df.groupby("_period", as_index=False)[["revenue", "cost"]].sum()
        avg_revenue = float(grouped["revenue"].mean())
        avg_cost = float(grouped["cost"].mean())

        if "churn_rate" in df.columns and df["churn_rate"].notna().any():
            churn_series = pd.to_numeric(df["churn_rate"], errors="coerce").dropna()
            base_churn = float(churn_series.mean()) if not churn_series.empty else _DEFAULT_CHURN_RATE
        else:
            base_churn = _DEFAULT_CHURN_RATE

        base_churn = min(0.99, max(0.0, base_churn))
        periods = sorted(p for p in grouped["_period"].tolist() if _MONTH_RE.match(str(p)))
        last_month = periods[-1] if periods else None
        return avg_revenue, avg_cost, base_churn, last_month

    def _compute_baseline_python(
        self,
        baseline_rows: list[dict[str, Any]],
        params: SimulationParameters,
    ) -> tuple[float, float, float, str | None]:
        filtered = list(baseline_rows)
        if params.region and any("region" in r for r in filtered):
            target_region = params.region.strip().lower()
            filtered = [
                r for r in filtered
                if str(r.get("region", "")).strip().lower() == target_region
            ]
        if params.category and any("category" in r for r in filtered):
            target_cat = params.category.strip().lower()
            filtered = [
                r for r in filtered
                if str(r.get("category", "")).strip().lower() == target_cat
            ]

        if not filtered:
            return 0.0, 0.0, _DEFAULT_CHURN_RATE, None

        has_month = any(r.get("month") for r in filtered)
        has_sale_date = any(r.get("sale_date") for r in filtered)

        period_totals: dict[str, list[float]] = {}
        churn_values: list[float] = []

        for row in filtered:
            if has_month and row.get("month"):
                period = str(row["month"])[:7]
            elif has_sale_date and row.get("sale_date"):
                period = str(row["sale_date"])[:7]
            else:
                period = "baseline"

            rev = float(row.get("revenue") or 0.0)
            cost = float(row.get("cost") or 0.0)
            if period not in period_totals:
                period_totals[period] = [0.0, 0.0]
            period_totals[period][0] += rev
            period_totals[period][1] += cost

            if row.get("churn_rate") is not None:
                churn_values.append(float(row["churn_rate"]))

        n_periods = len(period_totals)
        avg_revenue = sum(v[0] for v in period_totals.values()) / n_periods
        avg_cost = sum(v[1] for v in period_totals.values()) / n_periods
        base_churn = (
            sum(churn_values) / len(churn_values)
            if churn_values
            else _DEFAULT_CHURN_RATE
        )
        base_churn = min(0.99, max(0.0, base_churn))

        month_periods = sorted(p for p in period_totals if _MONTH_RE.match(p))
        last_month = month_periods[-1] if month_periods else None
        return avg_revenue, avg_cost, base_churn, last_month

    def run_scenario(
        self,
        baseline_rows: list[dict[str, Any]],
        params: SimulationParameters,
        language: Language = "pt",
    ) -> dict[str, Any]:
        """Run a multi-month what-if scenario simulation over historical baseline rows."""
        horizon = max(1, int(params.horizon_months))

        if self.use_pandas:
            avg_rev, avg_cost, base_churn, last_month = self._compute_baseline_pandas(
                baseline_rows, params
            )
            engine_name = "pandas"
        else:
            avg_rev, avg_cost, base_churn, last_month = self._compute_baseline_python(
                baseline_rows, params
            )
            engine_name = "python_fallback"

        price_factor = max(0.0, 1.0 + params.price_delta_pct / 100.0)
        volume_factor = max(0.0, 1.0 + params.volume_delta_pct / 100.0)
        cost_factor = max(0.0, 1.0 + params.cost_delta_pct / 100.0)

        sim_churn = min(0.99, max(0.0, base_churn * (1.0 + params.churn_delta_pct / 100.0)))
        retention_ratio = (
            (1.0 - sim_churn) / (1.0 - base_churn)
            if base_churn < 1.0
            else 1.0
        )

        projection: list[dict[str, Any]] = []
        base_total_rev = 0.0
        sim_total_rev = 0.0
        base_total_cost = 0.0
        sim_total_cost = 0.0
        cumulative_profit_delta = 0.0
        cumulative_revenue_delta = 0.0

        for month_idx in range(1, horizon + 1):
            month_label = _advance_month(last_month, month_idx)
            retention_factor = retention_ratio ** month_idx

            base_rev = avg_rev
            base_cost = avg_cost
            base_profit = base_rev - base_cost

            sim_rev = base_rev * price_factor * volume_factor * retention_factor
            sim_cost = base_cost * volume_factor * cost_factor * retention_factor
            sim_profit = sim_rev - sim_cost

            base_margin_pct = (base_profit / base_rev * 100.0) if base_rev > 0 else 0.0
            sim_margin_pct = (sim_profit / sim_rev * 100.0) if sim_rev > 0 else 0.0

            rev_delta = sim_rev - base_rev
            profit_delta = sim_profit - base_profit
            cumulative_revenue_delta += rev_delta
            cumulative_profit_delta += profit_delta

            base_total_rev += base_rev
            sim_total_rev += sim_rev
            base_total_cost += base_cost
            sim_total_cost += sim_cost

            projection.append(
                {
                    "month": month_label,
                    "month_index": month_idx,
                    "baseline_revenue": round(base_rev, 2),
                    "simulated_revenue": round(sim_rev, 2),
                    "baseline_cost": round(base_cost, 2),
                    "simulated_cost": round(sim_cost, 2),
                    "baseline_profit": round(base_profit, 2),
                    "simulated_profit": round(sim_profit, 2),
                    "baseline_margin_pct": round(base_margin_pct, 2),
                    "simulated_margin_pct": round(sim_margin_pct, 2),
                    "revenue_delta": round(rev_delta, 2),
                    "profit_delta": round(profit_delta, 2),
                    "cumulative_revenue_delta": round(cumulative_revenue_delta, 2),
                    "cumulative_profit_delta": round(cumulative_profit_delta, 2),
                }
            )

        base_total_profit = base_total_rev - base_total_cost
        sim_total_profit = sim_total_rev - sim_total_cost
        rev_impact = sim_total_rev - base_total_rev
        cost_impact = sim_total_cost - base_total_cost
        profit_impact = sim_total_profit - base_total_profit

        rev_impact_pct = (rev_impact / base_total_rev * 100.0) if base_total_rev > 0 else 0.0
        profit_impact_pct = (
            (profit_impact / abs(base_total_profit) * 100.0)
            if base_total_profit != 0
            else 0.0
        )
        base_margin_total_pct = (
            (base_total_profit / base_total_rev * 100.0) if base_total_rev > 0 else 0.0
        )
        sim_margin_total_pct = (
            (sim_total_profit / sim_total_rev * 100.0) if sim_total_rev > 0 else 0.0
        )

        summary = {
            "horizon_months": horizon,
            "engine": engine_name,
            "baseline_monthly_revenue": round(avg_rev, 2),
            "baseline_monthly_cost": round(avg_cost, 2),
            "baseline_churn_rate": round(base_churn, 4),
            "simulated_churn_rate": round(sim_churn, 4),
            "baseline_total_revenue": round(base_total_rev, 2),
            "simulated_total_revenue": round(sim_total_rev, 2),
            "revenue_impact": round(rev_impact, 2),
            "revenue_impact_pct": round(rev_impact_pct, 2),
            "baseline_total_cost": round(base_total_cost, 2),
            "simulated_total_cost": round(sim_total_cost, 2),
            "cost_impact": round(cost_impact, 2),
            "baseline_total_profit": round(base_total_profit, 2),
            "simulated_total_profit": round(sim_total_profit, 2),
            "profit_impact": round(profit_impact, 2),
            "profit_impact_pct": round(profit_impact_pct, 2),
            "baseline_gross_margin_pct": round(base_margin_total_pct, 2),
            "simulated_gross_margin_pct": round(sim_margin_total_pct, 2),
            "gross_margin_delta_pp": round(sim_margin_total_pct - base_margin_total_pct, 2),
            "cumulative_impact": round(profit_impact, 2),
        }

        chart = _build_chart_spec(projection, horizon, language)
        return {
            "summary": summary,
            "monthly_projection": projection,
            "chart": chart,
        }
