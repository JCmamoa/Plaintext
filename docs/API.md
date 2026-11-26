# Referência da API REST — Gestor AI Analytics

Base URL padrão local/Docker: `http://localhost:8000`
Documentação interativa automática (OpenAPI/Swagger): `http://localhost:8000/docs`

---

## 1. `GET /health`

Verifica a disponibilidade da API, do banco de dados, do cache e da configuração dos provedores LLM.

### Resposta (`200 OK` ou `503 Service Unavailable`)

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

---

## 2. `GET /api/v1/filters`

Retorna os valores disponíveis para popular os filtros rápidos do frontend.

### Resposta (`200 OK`)

```json
{
  "regions": ["Europe", "Nordeste", "North America", "Sudeste", "Sul"],
  "categories": ["Analytics", "Hardware", "SaaS", "Services"],
  "segments": ["Enterprise", "Mid-Market", "SMB"],
  "months": ["2026-01", "2026-02", "2026-03", "..."],
  "period_days": [30, 90, 180, 365]
}
```

---

## 3. `POST /api/v1/chat`

Executa o pipeline completo: validação de entrada, rate limit, checagem de orçamento, detecção de idioma (`pt`/`en`), roteamento de intenção, consulta ao cache, planejamento via LLM (com retry + fallback), execução SQL read-only ou simulação Pandas e contabilização de custo.

### Request Body (`application/json`)

| Campo | Tipo | Obrigatório | Descrição |
| :--- | :--- | :---: | :--- |
| `session_id` | `string` | Sim | Identificador da sessão (`[a-zA-Z0-9_-]`, 1–128 chars) |
| `message` | `string` | Sim | Pergunta em português ou inglês (máx. `MAX_QUERY_LENGTH`) |
| `language_hint` | `"pt" \| "en" \| null` | Não | Força o idioma de saída quando informado |
| `region_filter` | `string \| null` | Não | Filtro de região (`Sudeste`, `Sul`, `Nordeste`, `North America`, `Europe`) |
| `category_filter` | `string \| null` | Não | Filtro de categoria (`SaaS`, `Hardware`, `Services`, `Analytics`) |
| `period_days` | `integer \| null` | Não | Janela de período (`30`, `90`, `180`, `365`) |

### Exemplo (`curl`) — Consulta SQL em Português

```bash
curl -s -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "exec-01",
    "message": "Qual a receita total por região?",
    "language_hint": "pt"
  }' | jq .
```

### Exemplo (`curl`) — Simulação *What-If*

```bash
curl -s -X POST http://localhost:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "exec-01",
    "message": "Simule aumentar preço em 10% e reduzir custos em 5% nos próximos 6 meses"
  }' | jq .
```

### Resposta (`200 OK`)

```json
{
  "request_id": "af462094-a083-4e78-80d3-d0ff5df42ded",
  "session_id": "exec-01",
  "language": "pt",
  "intent": "sql_query",
  "answer": "Distribuição de receita, pedidos e lucro bruto por região.",
  "sql_executed": "SELECT s.region, COUNT(s.sale_id) AS total_orders, ROUND(SUM(s.revenue), 2) AS total_revenue, ROUND(SUM(s.cost), 2) AS total_cost, ROUND(SUM(s.revenue - s.cost), 2) AS gross_profit FROM sales s GROUP BY s.region ORDER BY total_revenue DESC LIMIT 500",
  "rows": [
    {
      "region": "Sudeste",
      "total_orders": 60,
      "total_revenue": 1179880.5,
      "total_cost": 500455.0,
      "gross_profit": 679425.5
    }
  ],
  "simulation_summary": null,
  "chart": {
    "chart_type": "bar",
    "title": "Receita Total por Região",
    "x": "region",
    "y": "total_revenue",
    "color": "",
    "data": []
  },
  "cached": false,
  "cost": {
    "prompt_tokens": 176,
    "completion_tokens": 110,
    "total_tokens": 286,
    "cost_usd": 0.000162,
    "model_used": "gpt-4o-mini",
    "used_fallback": false
  },
  "session_cost": {
    "session_id": "exec-01",
    "total_requests": 1,
    "total_tokens": 286,
    "total_cost_usd": 0.000162,
    "budget_limit_usd": 0.5,
    "remaining_budget_usd": 0.499838
  },
  "warnings": []
}
```

### Códigos de Erro HTTP

| Status | Causa |
| :---: | :--- |
| `400` | Entrada inválida (`ValidationError`) ou SQL bloqueado pela política Read-Only (`SQLValidationError`) |
| `402` | Orçamento da sessão excedido (`BudgetExceededError`) |
| `429` | Limite de requisições por janela de tempo atingido (`RateLimitExceededError`) |
| `502` | Falha nos provedores LLM (principal e fallback) ou saída estruturada inválida |
| `500` | Erro interno inesperado |

---

## 4. `GET /api/v1/session/{session_id}/cost`

Retorna o uso acumulado de requisições, tokens, gasto em USD e orçamento restante de uma sessão.

### Resposta (`200 OK`)

```json
{
  "session_id": "exec-01",
  "total_requests": 3,
  "total_tokens": 2117,
  "total_cost_usd": 0.000503,
  "budget_limit_usd": 0.5,
  "remaining_budget_usd": 0.499497
}
```
