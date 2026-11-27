# 📊 Gestor AI Analytics

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-REST%20API-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Plotly%20UI-FF4B4B?logo=streamlit&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Read--Only-336791?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Query%20Cache-DC382D?logo=redis&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-55%20Passing-22c55e)
![License](https://img.shields.io/badge/License-MIT-blue)

**Copiloto Executivo Bilíngue (PT / EN)** que transforma perguntas de negócio em linguagem natural em **consultas SQL estritamente Read-Only**, **visualizações interativas Plotly** e **simulações financeiras *what-if* com Pandas**, protegido por guardrails de segurança, cache distribuído, controle de orçamento por sessão e fallback automático de LLM.

> 🔗 **Repositório:** [github.com/JCmamoa/Plaintext](https://github.com/JCmamoa/Plaintext)
> 🌐 **Showcase Interativo (GitHub Pages):** [jcmamoa.github.io/Plaintext](https://jcmamoa.github.io/Plaintext/) *(ative Pages em `main` / `/docs`)*

---

## About

**Gestor AI Analytics** is a bilingual (**PT / EN**) executive analytics copilot designed for production safety, observability, and cost control. It translates natural-language questions into validated read-only SQL queries, dynamic Plotly visualizations, and multi-month Pandas what-if simulations.

- **Website:** `https://jcmamoa.github.io/Plaintext/`
- **Topics:** `python`, `fastapi`, `streamlit`, `plotly`, `postgresql`, `redis`, `pandas`, `llm`, `analytics`, `sql-security`, `docker`

## Description

The platform separates user interaction, API orchestration, LLM planning, and read-only data execution into 4 decoupled layers:
1. **Frontend (`frontend/app.py`):** Bilingual Streamlit + Plotly chat interface with quick filters, session cost tracking, API health indicators, and automatic embedded demo fallback.
2. **Backend / Orchestrator (`backend/`):** FastAPI REST service enforcing input validation, sliding-window rate limits (`HTTP 429`), session USD budget caps (`HTTP 402`), deterministic SHA-256 Redis/in-memory caching, retry + fallback resilience, and structured JSON logging.
3. **AI Layer (`backend/ai/`):** Primary and fallback LLM providers (`OpenAI-compatible`, `Anthropic`, and zero-key `LocalMockLLMProvider`) producing strictly validated `StructuredAIPlan` outputs.
4. **Data & Simulation (`backend/data/`, `db/`):** Strict read-only SQL validator (`SELECT` / `WITH` allowlist), PostgreSQL (`analytics_readonly`) + SQLite (`?mode=ro`) executor, and Pandas what-if simulation engine.

## Releases

- **Current Release:** [`v1.0.0`](CHANGELOG.md) (2026-11-26) — Full 4-layer platform, standalone Streamlit mode, interactive HTML showcase, complete documentation (`ARCHITECTURE.md`, `API.md`, `DATABASE.md`, `DEPLOYMENT.md`, ADRs `001..003`), and `55/55` passing tests.
- **Release Notes:** See [`CHANGELOG.md`](CHANGELOG.md).

---

## Sumário da Documentação

| Documento | Conteúdo |
| :--- | :--- |
| [**ARCHITECTURE.md**](docs/ARCHITECTURE.md) | Diagramas das 4 camadas, sequência ponta a ponta e mapa completo de módulos |
| [**API.md**](docs/API.md) | Especificação REST (`/health`, `/filters`, `/chat`, `/session/{id}/cost`), `curl` e códigos HTTP |
| [**DATABASE.md**](docs/DATABASE.md) | Diagrama ER, dataset de 2026, role `analytics_readonly` e política do validador SQL |
| [**DEPLOYMENT.md**](docs/DEPLOYMENT.md) | Guias para GitHub Pages, Streamlit Cloud, Docker Compose e tabela de `.env` |
| [**DEMO.md**](docs/DEMO.md) | Evidências reais de execução (SQL gerado, respostas JSON, cache hit, fallback e bloqueio SQL) |
| [**docs/index.html**](docs/index.html) | Painel bilíngue interativo estático gerado a partir de saídas reais do backend |
| [**docs/adr/**](docs/adr) | *Architecture Decision Records* (ADRs 001, 002 e 003) |

---

## Visual Showcase (Saídas Reais do Backend)

| Consulta SQL em Português (Receita por Região) | Simulação *What-If* 6 Meses (+10% Preço, -5% Volume, -4% Custo) |
| :---: | :---: |
| ![Receita por Região](docs/assets/revenue_by_region.svg) | ![Simulação What-If](docs/assets/scenario_simulation.svg) |

---

## Arquitetura (4 Camadas Desacopladas)

```mermaid
flowchart LR
    User["Gestor (PT / EN)"] --> FE["1. Frontend (Streamlit + Plotly)\nChat Bilíngue · Filtros · Custos · Status"]
    FE -->|HTTP / REST JSON| API["2. Backend / Orquestrador (FastAPI)\nValidação · Rate Limit · Budget · Cache · Logs JSON"]
    API --> AI["3. Camada de IA\nLLM Principal + LLM Fallback + Structured Outputs"]
    API --> DATA["4. Dados & Simulação\nValidador SQL Read-Only · PostgreSQL/SQLite · Motor Pandas"]
```

### Destaques de Engenharia (Production-Grade)

| Pilar | Implementação | Arquivo Principal |
| :--- | :--- | :--- |
| **Segurança SQL (Dupla Camada)** | Allowlist de tabelas, bloqueio de DDL/DML, comentários, multi-statements e `LIMIT` obrigatório + role `analytics_readonly` (`default_transaction_read_only=on`) | [`backend/data/sql_validator.py`](backend/data/sql_validator.py) |
| **Resiliência & Fallback de LLM** | Retries com *exponential backoff*, failover automático para LLM secundário e logs estruturados em JSON com `correlation_id` | [`backend/resilience/retry.py`](backend/resilience/retry.py) |
| **Structured Outputs** | Validação estrita do plano de execução (`intent`, `language`, `chart_type`, limites numéricos de simulação) | [`backend/ai/structured.py`](backend/ai/structured.py) |
| **Controle de Custo & Rate Limit** | Rate limiting por janela deslizante (`HTTP 429`) e teto de orçamento em USD por sessão (`HTTP 402`) | [`backend/resilience/rate_limiter.py`](backend/resilience/rate_limiter.py) |
| **Cache Determinístico** | Cache em Redis com chave SHA-256 (`intent \| language \| query \| filters`) e fallback em memória com TTL | [`backend/resilience/cache.py`](backend/resilience/cache.py) |
| **Motor de Simulação What-If** | Projeção multi-mês de receita, custo, lucro bruto, margem e churn em Pandas (com fallback tabular puro-Python) | [`backend/data/simulator.py`](backend/data/simulator.py) |
| **Portabilidade Zero-Infra** | Funciona com **Docker (PostgreSQL + Redis)** em produção e também em modo standalone (**SQLite RO + Cache em Memória + Mock Bilíngue**) | [`frontend/app.py`](frontend/app.py) |

---

## Como Rodar Localmente

### Opção 1: Docker Compose (PostgreSQL + Redis + FastAPI + Streamlit)

```bash
git clone https://github.com/JCmamoa/Plaintext.git
cd Plaintext
cp .env.example .env
docker compose up --build -d
```

- **Streamlit UI:** [http://localhost:8501](http://localhost:8501)
- **FastAPI Docs (Swagger):** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health Check:** [http://localhost:8000/health](http://localhost:8000/health)

### Opção 2: Python Local (Sem Docker)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Terminal 1: Backend FastAPI
uvicorn backend.app:app --reload --host 0.0.0.0 --port 8000

# Terminal 2: Frontend Streamlit
API_URL=http://localhost:8000 streamlit run frontend/app.py --server.port 8501
```

---

## Testes & Reprodução das Evidências

```bash
# Compilação de bytecode
python3 -m compileall -q backend frontend db tests scripts

# Suíte completa (55 testes unitários e E2E)
python3 -m unittest discover -s tests -p "test_*.py" -v

# Regenerar gráficos SVG, DEMO.md e docs/index.html a partir do backend real
python3 scripts/generate_showcase.py
```

---

## Governança, Segurança & Licença

- [**SECURITY.md**](SECURITY.md) — Política de segurança, isolamento SQL Read-Only e proteção de credenciais
- [**CONTRIBUTING.md**](CONTRIBUTING.md) — Guia de contribuição e checklist de validação
- [**LICENSE**](LICENSE) — Licença MIT

