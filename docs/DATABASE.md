# Modelo de Dados & Segurança SQL — Gestor AI Analytics

O banco analítico suporta **PostgreSQL 16** em produção (com role isolada `analytics_readonly`) e **SQLite** em modo somente leitura (`?mode=ro`) para execução local e demonstrações sem infraestrutura externa.

---

## 1. Diagrama Entidade-Relacionamento (ER)

```mermaid
erDiagram
    PRODUCTS ||--o{ SALES : "sold_in"
    CUSTOMERS ||--o{ SALES : "purchases"

    PRODUCTS {
        integer product_id PK
        text sku UK
        text name
        text category "SaaS | Hardware | Services | Analytics"
        numeric unit_price
        numeric unit_cost
    }

    CUSTOMERS {
        integer customer_id PK
        text name
        text segment "Enterprise | Mid-Market | SMB"
        text region "Sudeste | Sul | Nordeste | North America | Europe"
        text created_at
        integer is_churned "0 ou 1"
    }

    SALES {
        integer sale_id PK
        text sale_date "YYYY-MM-DD"
        integer customer_id FK
        integer product_id FK
        text region
        integer quantity
        numeric revenue
        numeric cost
        numeric discount_pct
    }

    MONTHLY_KPIS {
        text month PK "YYYY-MM"
        text region PK
        numeric revenue
        numeric cost
        numeric gross_margin
        integer active_customers
        numeric churn_rate
    }
```

---

## 2. Volume de Dados Seed (Ano Base 2026)

- **`products`**: 12 produtos distribuídos nas categorias `SaaS`, `Hardware`, `Services` e `Analytics`.
- **`customers`**: 25 clientes corporativos nos segmentos `Enterprise`, `Mid-Market` e `SMB` em 5 regiões.
- **`sales`**: 300 transações distribuídas ao longo dos 12 meses de 2026.
- **`monthly_kpis`**: 60 registros consolidados (12 meses × 5 regiões).

Arquivos de carga:
- PostgreSQL: [`db/init.sql`](../db/init.sql) (inclui criação da role `analytics_readonly` com apenas `SELECT`).
- SQLite local: [`db/seed_sqlite.py`](../db/seed_sqlite.py) (`ensure_sqlite_db`, idempotente).

---

## 3. Política de Segurança SQL Read-Only

Toda consulta passa por [`backend/data/sql_validator.py`](../backend/data/sql_validator.py) antes de tocar o banco:

1. **Ponto de entrada estrito:** aceita apenas `SELECT` ou `WITH ... SELECT`.
2. **Sem comentários ou empilhamento:** rejeita `--`, `/* ... */` e múltiplas instruções separadas por `;`.
3. **Bloqueio de palavras-chave perigosas** (fora de literais string): `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `REPLACE`, `GRANT`, `REVOKE`, `EXEC`, `EXECUTE`, `CALL`, `MERGE`, `ATTACH`, `DETACH`, `PRAGMA`, `VACUUM`, `COPY`, `PG_SLEEP`, `PG_TERMINATE_BACKEND`, `DBLINK`, `LO_IMPORT`, entre outras.
4. **Allowlist de tabelas:** apenas `products`, `customers`, `sales` e `monthly_kpis` (além de aliases de CTE declarados em `WITH`).
5. **Proteção contra varredura irrestrita:** injeta ou limita `LIMIT` para no máximo `DB_MAX_ROWS` (padrão `500`) e aplica `DB_QUERY_TIMEOUT_MS` (`5000ms`).
