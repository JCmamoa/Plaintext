# Live Execution Proof (`scripts/generate_showcase.py`)

All outputs below were produced directly by `BackendAPIHandler` + `OrchestratorService` against the seeded read-only SQLite database.

## 1. System Health (`GET /health`)
```json
{
  "status": "ok",
  "components": {
    "api": "ok",
    "database": {
      "status": "ok",
      "backend": "sqlite"
    },
    "cache": {
      "status": "ok",
      "backend": "memory"
    },
    "llm": {
      "status": "mock",
      "primary_provider": "mock",
      "fallback_provider": "mock"
    }
  }
}
```

## 1. Portuguese SQL Query (Revenue by Region)
- **Prompt:** `Qual a receita total por região?`
- **Detected Language / Intent:** `pt` / `sql_query`
- **Cached:** `False` | **Model:** `gpt-4o-mini` | **Cost:** `$0.000162`
- **Answer:** Distribuição de receita, pedidos e lucro bruto por região.
```sql
SELECT s.region, COUNT(s.sale_id) AS total_orders, ROUND(SUM(s.revenue), 2) AS total_revenue, ROUND(SUM(s.cost), 2) AS total_cost, ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit FROM sales s GROUP BY s.region ORDER BY total_revenue DESC LIMIT 500
```
**Sample Rows (top 3):**
```json
[
  {
    "region": "Sudeste",
    "total_orders": 60,
    "total_revenue": 1179880.5,
    "total_cost": 500455.0,
    "gross_profit": 679425.5
  },
  {
    "region": "North America",
    "total_orders": 60,
    "total_revenue": 1027393.5,
    "total_cost": 431650.0,
    "gross_profit": 595743.5
  },
  {
    "region": "Europe",
    "total_orders": 60,
    "total_revenue": 979408.0,
    "total_cost": 413755.0,
    "gross_profit": 565653.0
  }
]
```

## 2. Instant Cache Hit ($0.0000 Cost)
- **Prompt:** `Qual a receita total por região?`
- **Detected Language / Intent:** `pt` / `sql_query`
- **Cached:** `True` | **Model:** `cache` | **Cost:** `$0.000000`
- **Answer:** Distribuição de receita, pedidos e lucro bruto por região.
```sql
SELECT s.region, COUNT(s.sale_id) AS total_orders, ROUND(SUM(s.revenue), 2) AS total_revenue, ROUND(SUM(s.cost), 2) AS total_cost, ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit FROM sales s GROUP BY s.region ORDER BY total_revenue DESC LIMIT 500
```
**Sample Rows (top 3):**
```json
[
  {
    "region": "Sudeste",
    "total_orders": 60,
    "total_revenue": 1179880.5,
    "total_cost": 500455.0,
    "gross_profit": 679425.5
  },
  {
    "region": "North America",
    "total_orders": 60,
    "total_revenue": 1027393.5,
    "total_cost": 431650.0,
    "gross_profit": 595743.5
  },
  {
    "region": "Europe",
    "total_orders": 60,
    "total_revenue": 979408.0,
    "total_cost": 413755.0,
    "gross_profit": 565653.0
  }
]
```

## 3. English SQL Query (Top Products by Margin)
- **Prompt:** `Show top products by revenue and margin`
- **Detected Language / Intent:** `en` / `sql_query`
- **Cached:** `False` | **Model:** `gpt-4o-mini` | **Cost:** `$0.000174`
- **Answer:** Top products ranked by total revenue and gross profit.
```sql
SELECT p.name AS product_name, p.category, SUM(s.quantity) AS total_units, ROUND(SUM(s.revenue), 2) AS total_revenue, ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit FROM sales s JOIN products p ON s.product_id = p.product_id GROUP BY p.product_id, p.name, p.category ORDER BY total_revenue DESC LIMIT 10
```
**Sample Rows (top 3):**
```json
[
  {
    "product_name": "Onboarding & Migration",
    "category": "Services",
    "total_units": 565,
    "total_revenue": 796950.0,
    "gross_profit": 373200.0
  },
  {
    "product_name": "Dedicated TAM Retainer",
    "category": "Services",
    "total_units": 372,
    "total_revenue": 767910.0,
    "gross_profit": 340110.0
  },
  {
    "product_name": "Gestor Enterprise Suite",
    "category": "SaaS",
    "total_units": 412,
    "total_revenue": 465720.0,
    "gross_profit": 379200.0
  }
]
```

## 4. Pandas What-If Simulation (+10% Price, -5% Volume, -4% Cost)
- **Prompt:** `Simule aumentar preço em 10%, reduzir volume em 5% e cortar custos em 4% nos próximos 6 meses`
- **Detected Language / Intent:** `pt` / `scenario_simulation`
- **Cached:** `False` | **Model:** `gpt-4o-mini` | **Cost:** `$0.000167`
- **Answer:** Simulação financeira configurada para horizonte de 6 meses com ajustes de: preço +10.0%, volume -5.0%, custos -4.0%, churn +0.0%.

**Projeção (6 meses):** Impacto na receita `+104,190.84` (`+4.50%`), impacto no lucro `+190,349.44`, margem bruta projetada `63.10%`.
```sql
SELECT month, region, revenue, cost, churn_rate FROM monthly_kpis ORDER BY month ASC LIMIT 500
```
**Sample Rows (top 3):**
```json
[
  {
    "month": "2027-01",
    "month_index": 1,
    "baseline_revenue": 385892.0,
    "simulated_revenue": 403257.14,
    "baseline_cost": 163179.17,
    "simulated_cost": 148819.4,
    "baseline_profit": 222712.83,
    "simulated_profit": 254437.74,
    "baseline_margin_pct": 57.71,
    "simulated_margin_pct": 63.1,
    "revenue_delta": 17365.14,
    "profit_delta": 31724.91,
    "cumulative_revenue_delta": 17365.14,
    "cumulative_profit_delta": 31724.91
  },
  {
    "month": "2027-02",
    "month_index": 2,
    "baseline_revenue": 385892.0,
    "simulated_revenue": 403257.14,
    "baseline_cost": 163179.17,
    "simulated_cost": 148819.4,
    "baseline_profit": 222712.83,
    "simulated_profit": 254437.74,
    "baseline_margin_pct": 57.71,
    "simulated_margin_pct": 63.1,
    "revenue_delta": 17365.14,
    "profit_delta": 31724.91,
    "cumulative_revenue_delta": 34730.28,
    "cumulative_profit_delta": 63449.81
  },
  {
    "month": "2027-03",
    "month_index": 3,
    "baseline_revenue": 385892.0,
    "simulated_revenue": 403257.14,
    "baseline_cost": 163179.17,
    "simulated_cost": 148819.4,
    "baseline_profit": 222712.83,
    "simulated_profit": 254437.74,
    "baseline_margin_pct": 57.71,
    "simulated_margin_pct": 63.1,
    "revenue_delta": 17365.14,
    "profit_delta": 31724.91,
    "cumulative_revenue_delta": 52095.42,
    "cumulative_profit_delta": 95174.72
  }
]
```

## 5. Resilience: Primary LLM Outage -> Automatic Fallback
- **Prompt:** `What is monthly revenue and churn trend?`
- **Detected Language / Intent:** `en` / `sql_query`
- **Cached:** `False` | **Model:** `fallback-llm-active` | **Cost:** `$0.000467`
- **Answer:** Querying monthly churn rate trend and active customers from monthly_kpis.
```sql
SELECT month, ROUND(AVG(churn_rate), 4) AS avg_churn_rate, SUM(active_customers) AS active_customers, ROUND(SUM(revenue), 2) AS total_revenue FROM monthly_kpis GROUP BY month ORDER BY month ASC LIMIT 500
```
**Sample Rows (top 3):**
```json
[
  {
    "month": "2026-01",
    "avg_churn_rate": 0.0257,
    "active_customers": 550,
    "total_revenue": 310778.0
  },
  {
    "month": "2026-02",
    "avg_churn_rate": 0.0265,
    "active_customers": 560,
    "total_revenue": 344377.5
  },
  {
    "month": "2026-03",
    "avg_churn_rate": 0.0256,
    "active_customers": 570,
    "total_revenue": 371985.0
  }
]
```

## 6. Read-Only SQL Security Guardrail
```json
{
  "blocked": true,
  "attempted_sql": "SELECT * FROM sales; DROP TABLE sales; --",
  "reason": "SQL line comments ('--') are not allowed."
}
```

## 7. Session Cost Summary (`GET /api/v1/session/recruiter-demo/cost`)
```json
{
  "session_id": "recruiter-demo",
  "total_requests": 3,
  "total_tokens": 2117,
  "total_cost_usd": 0.000503,
  "budget_limit_usd": 0.5,
  "remaining_budget_usd": 0.499497
}
```
