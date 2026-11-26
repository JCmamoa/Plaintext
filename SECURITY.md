# Security Policy

## Architectural Security Controls

- **Strict Read-Only SQL Enforcement:** Only single-statement `SELECT` / `WITH ... SELECT` queries on allowlisted tables (`products`, `customers`, `sales`, `monthly_kpis`) are permitted via `backend/data/sql_validator.py`.
- **Database Session Isolation:** PostgreSQL connects as `analytics_readonly` with `default_transaction_read_only=on` and `statement_timeout`; local SQLite runs in URI `?mode=ro` read-only mode.
- **Abuse & Cost Controls:** Sliding-window rate limiting (`HTTP 429`), per-session USD spend limits (`HTTP 402`), and strict query length/character sanitization.
- **Secret Hygiene:** Never commit `.env` files or API keys; use `.env.example` as a template.

## Reporting a Vulnerability

Please open a private security advisory in GitHub (**Security → Advisories → Report a vulnerability**) with steps to reproduce and expected impact.
