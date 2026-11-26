# 📊 Gestor AI Analytics

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-REST%20API-009688?logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-Plotly%20UI-FF4B4B?logo=streamlit&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Read--Only-336791?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Query%20Cache-DC382D?logo=redis&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-55%20Passing-22c55e)

**Copiloto Executivo Bilíngue (PT / EN)** que transforma perguntas de negócio em linguagem natural em **consultas SQL estritamente Read-Only**, **visualizações interativas Plotly** e **simulações financeiras *what-if* com Pandas**, protegido por guardrails de segurança, cache distribuído, controle de orçamento por sessão e fallback automático de LLM.

> 🔍 **Demonstração Interativa & Evidências Reais:**
> - 🌐 **[Interactive Portfolio Showcase (GitHub Pages)](docs/index.html)** — Painel interativo bilíngue gerado a partir de saídas reais do backend.
> - 📄 **[Live Execution Proof (`docs/DEMO.md`)](docs/DEMO.md)** — Respostas JSON reais, SQL validado, projeções e bloqueios de segurança.
> - 📐 **[Architecture Decision Records (`docs/adr/`)](docs/adr)** — Decisões de engenharia e trade-offs documentados.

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

## Como Tornar Visível Online para Recrutadores (Deploy Gratuito)

1. **GitHub Pages (Showcase Interativo — 30 segundos):**
   - No repositório GitHub, acesse **Settings → Pages → Build and deployment → Deploy from a branch → `main` / `/docs`**.
   - O arquivo [`docs/index.html`](docs/index.html) publica automaticamente o painel bilíngue interativo com dados reais gerados por [`scripts/generate_showcase.py`](scripts/generate_showcase.py).
2. **Streamlit Community Cloud (App Interativo ao Vivo — 1 clique):**
   - Conecte o repositório em [share.streamlit.io](https://share.streamlit.io) apontando para **`frontend/app.py`** (usa [`requirements.txt`](requirements.txt) da raiz).
   - Como o frontend possui **Modo Demo Integrado** automático (`STANDALONE_MODE=auto`), ele executa o `BackendAPIHandler` e o SQLite read-only diretamente no app caso não exista uma API externa configurada.

---

## Como Rodar Localmente

### Opção 1: Docker Compose (Stack Completa: PostgreSQL + Redis + FastAPI + Streamlit)

```bash
cp .env.example .env
docker compose up --build -d
```

- **Streamlit UI:** [http://localhost:8501](http://localhost:8501)
- **FastAPI Docs (Swagger):** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Health Check:** [http://localhost:8000/health](http://localhost:8000/health)

> Por padrão, `PRIMARY_LLM_PROVIDER=mock` funciona sem API keys externas. Para usar um modelo real, defina `PRIMARY_LLM_PROVIDER=openai` (ou `anthropic`) e `PRIMARY_LLM_API_KEY` no `.env`.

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

## Endpoints da API REST

| Método | Rota | Descrição |
| :--- | :--- | :--- |
| `GET` | `/health` | Status da API, banco de dados, cache e provedores LLM |
| `GET` | `/api/v1/filters` | Regiões, categorias, segmentos e períodos disponíveis |
| `POST` | `/api/v1/chat` | Pipeline completo (validação, idioma, intenção, cache, LLM, SQL/simulação, custo) |
| `GET` | `/api/v1/session/{session_id}/cost` | Tokens consumidos, gasto acumulado (USD) e saldo restante da sessão |
