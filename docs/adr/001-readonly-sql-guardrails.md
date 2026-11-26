# ADR 001: Strict Read-Only SQL Guardrails & Dual-Layer Enforcement

- **Status:** Accepted
- **Context:** Natural-language-to-SQL assistants can produce destructive statements (`DROP`, `DELETE`, `UPDATE`), stacked queries (`;`), or access unauthorized system tables if an LLM hallucinates or is prompt-injected.
- **Decision:** Enforce read-only safety at **two independent layers**:
  1. **Application AST/Lexical Validator (`backend/data/sql_validator.py`)**: Rejects empty queries, SQL comments (`--`, `/*`), multi-statements, any non-`SELECT`/`WITH` entrypoint, forbidden DDL/DML/admin keywords outside string literals, and non-allowlisted tables (`products`, `customers`, `sales`, `monthly_kpis`), while injecting or capping a top-level `LIMIT`.
  2. **Database Session Isolation (`backend/data/db_executor.py` & `db/init.sql`)**: Connects to PostgreSQL using a dedicated `analytics_readonly` role with `default_transaction_read_only=on` and `statement_timeout`, and opens SQLite in `file:...?mode=ro` URI mode with a progress-handler timeout.
- **Consequences:** Even if the LLM layer is compromised, write mutations and long-running scans cannot execute.
