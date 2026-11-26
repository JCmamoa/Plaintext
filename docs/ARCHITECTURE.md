# Arquitetura Técnica — Gestor AI Analytics

Este documento detalha o desenho em **4 camadas desacopladas**, o ciclo de vida completo de uma requisição e os mecanismos de resiliência, observabilidade e segurança do projeto.

---

## 1. Visão Geral em 4 Camadas

```mermaid
flowchart TB
    U["Gestor / Usuário Executivo (PT / EN)"] --> FE

    subgraph L1["1. FRONTEND (Streamlit + Plotly)"]
        FE["frontend/app.py"]
        FE_F["• Chat bilíngue PT/EN & histórico\n• Filtros rápidos (Região, Categoria, Período)\n• Gráficos Plotly dinâmicos\n• Painel de custos da sessão & status da API\n• Fallback automático para Modo Demo Integrado"]
    end

    FE -->|HTTP / REST JSON| API

    subgraph L2["2. BACKEND / ORQUESTRADOR (FastAPI)"]
        API["backend/app.py & backend/orchestrator/service.py"]
        VAL["InputValidator + SlidingWindowRateLimiter + SessionBudgetGuard"]
        LANG["Detector de Idioma (PT/EN) + Roteador de Intenção"]
        CACHE["QueryCache (Redis 7 / In-Memory TTL)"]
        RET["ResilienceEngine (Retry Exponential Backoff + Fallback + Logs JSON)"]
    end

    API --> VAL --> LANG --> CACHE
    CACHE -->|Cache Miss| RET

    subgraph L3["3. CAMADA DE IA"]
        PRI["LLM Principal (OpenAI / Anthropic / LocalMock)"]
        FBK["LLM Fallback (Provedor Secundário)"]
        STR["Structured Outputs (parse_structured_plan)"]
    end

    RET --> PRI
    RET -.->|Failover após retries| FBK
    PRI --> STR
    FBK --> STR

    subgraph L4["4. DADOS & SIMULAÇÃO"]
        SQLV["Validador SQL Read-Only (SELECT/WITH apenas)"]
        DB["ReadOnlyDBExecutor (PostgreSQL RO / SQLite RO)"]
        SIM["PandasSimulationEngine (Cenários What-If)"]
    end

    STR -->|sql_query / general_analytics| SQLV --> DB
    STR -->|scenario_simulation| SQLV --> DB --> SIM
```

---

## 2. Ciclo de Vida de uma Requisição (`POST /api/v1/chat`)

```mermaid
sequenceDiagram
    autonumber
    participant UI as Streamlit UI
    participant API as FastAPI (backend/app.py)
    participant ORC as OrchestratorService
    participant RED as QueryCache (Redis/Memória)
    participant RES as ResilienceEngine + LLMs
    participant SQL as SQLValidator + DB RO
    participant SIM as PandasSimulationEngine

    UI->>API: POST /api/v1/chat {session_id, message, filters}
    API->>ORC: handle_chat(ChatRequest)
    ORC->>ORC: InputValidator + RateLimiter (429) + BudgetGuard (402)
    ORC->>ORC: detect_language() + route_intent()
    ORC->>RED: get(sha256(intent|lang|query|filters))
    alt Cache Hit
        RED-->>ORC: payload em cache
        ORC-->>API: ChatResponse (cached=true, cost=$0.00)
    else Cache Miss
        ORC->>RES: execute_with_fallback(primary_llm, fallback_llm)
        RES-->>ORC: LLMResult (StructuredAIPlan + tokens + cost_usd)
        alt intent == scenario_simulation
            ORC->>SQL: SELECT baseline (monthly_kpis / sales)
            SQL-->>ORC: baseline_rows
            ORC->>SIM: run_scenario(baseline_rows, SimulationParameters)
            SIM-->>ORC: summary + monthly_projection + ChartSpec
        else sql_query / general_analytics
            ORC->>SQL: validate_readonly_sql() + execute_select()
            SQL-->>ORC: rows
        end
        ORC->>ORC: SessionBudgetGuard.record_cost()
        ORC->>RED: set(cache_key, response_payload)
        ORC-->>API: ChatResponse
    end
    API-->>UI: 200 OK JSON
```

---

## 3. Mapa de Módulos e Responsabilidades

| Camada | Arquivo | Responsabilidade |
| :--- | :--- | :--- |
| **Config & Contratos** | [`backend/config.py`](../backend/config.py) | Carregamento imutável de variáveis de ambiente (`Settings.from_env`). |
| **Config & Contratos** | [`backend/models.py`](../backend/models.py) | Dataclasses compartilhadas (`ChatRequest`, `ChatResponse`, `ChartSpec`, `StructuredAIPlan`, `SimulationParameters`, `TokenCost`, `SessionCostSummary`). |
| **Resiliência** | [`backend/resilience/logger.py`](../backend/resilience/logger.py) | Logger JSON em linha única com `correlation_id` e metadados estruturados. |
| **Resiliência** | [`backend/resilience/rate_limiter.py`](../backend/resilience/rate_limiter.py) | Sanitização de entrada (`InputValidator`), limitador em janela deslizante (`SlidingWindowRateLimiter`) e teto financeiro por sessão (`SessionBudgetGuard`). |
| **Resiliência** | [`backend/resilience/cache.py`](../backend/resilience/cache.py) | Cache distribuído Redis com chave SHA-256 determinística e fallback LRU/TTL em memória thread-safe. |
| **Resiliência** | [`backend/resilience/retry.py`](../backend/resilience/retry.py) | Motor de retentativas com *exponential backoff* e failover transparente para LLM secundário. |
| **Orquestração** | [`backend/orchestrator/language.py`](../backend/orchestrator/language.py) | Classificador PT/EN baseado em diacrílicos, palavras-chave de negócio e hint explícito. |
| **Orquestração** | [`backend/orchestrator/router.py`](../backend/orchestrator/router.py) | Roteador determinístico de intenção (`scenario_simulation`, `sql_query`, `general_analytics`). |
| **Orquestração** | [`backend/orchestrator/service.py`](../backend/orchestrator/service.py) | Orquestrador central integrando validação, cache, IA, SQL, simulação e telemetria. |
| **API HTTP** | [`backend/app.py`](../backend/app.py) | Aplicação FastAPI + `BackendAPIHandler` desacoplado para execução REST ou embarcada. |
| **Camada de IA** | [`backend/ai/structured.py`](../backend/ai/structured.py) | Parser e validador estrito de Structured Outputs com clamping de parâmetros. |
| **Camada de IA** | [`backend/ai/llm_client.py`](../backend/ai/llm_client.py) | Clientes `OpenAICompatibleProvider`, `AnthropicProvider` e `LocalMockLLMProvider` bilíngue. |
| **Dados & Simulação** | [`backend/data/sql_validator.py`](../backend/data/sql_validator.py) | Guardrail SQL estritamente Read-Only (`SELECT` / `WITH`). |
| **Dados & Simulação** | [`backend/data/db_executor.py`](../backend/data/db_executor.py) | Executor PostgreSQL (`psycopg` read-only) e SQLite URI `?mode=ro` com timeout e row cap. |
| **Dados & Simulação** | [`backend/data/simulator.py`](../backend/data/simulator.py) | Motor de cenários *what-if* com Pandas e fallback tabular em Python puro. |
| **Frontend** | [`frontend/app.py`](../frontend/app.py) | Interface Streamlit bilíngue com Plotly, filtros rápidos, histórico e modo standalone. |
