# Changelog & Releases

All notable changes to **Gestor AI Analytics (`Plaintext`)** are documented in this file.

## [v1.0.0] - 2026-11-26

### Added
- **Frontend (`frontend/app.py`):** Bilingual (PT/EN) Streamlit + Plotly UI with quick filters, conversation history, dynamic charts (`bar`, `line`, `pie`, `scatter`, `table`), session cost tracker, API health badges, and automatic standalone embedded demo mode.
- **Backend & Orchestrator (`backend/`):** FastAPI REST API (`/health`, `/api/v1/filters`, `/api/v1/chat`, `/api/v1/session/{id}/cost`), PT/EN language detector, intent router (`sql_query`, `scenario_simulation`, `general_analytics`), sliding-window rate limiter (`HTTP 429`), session USD budget guard (`HTTP 402`), Redis + in-memory TTL cache, retry/fallback engine, and structured JSON logging with `correlation_id`.
- **AI Layer (`backend/ai/`):** Primary & fallback LLM providers (`OpenAICompatibleProvider`, `AnthropicProvider`, `LocalMockLLMProvider`) with strict `StructuredAIPlan` validation.
- **Data & Simulation (`backend/data/`, `db/`):** Strict Read-Only SQL validator (`SELECT` / `WITH` allowlist), PostgreSQL (`analytics_readonly`) + SQLite (`?mode=ro`) executor, and Pandas what-if scenario engine.
- **Documentation & Showcase (`docs/`):** `ARCHITECTURE.md`, `API.md`, `DATABASE.md`, `DEPLOYMENT.md`, `DEMO.md`, `index.html`, SVG charts, ADRs `001..003`, `LICENSE`, `SECURITY.md`, and `CONTRIBUTING.md`.

### Verification
- `python3 -m unittest discover -s tests -p "test_*.py" -v`: 55 / 55 tests passing.
