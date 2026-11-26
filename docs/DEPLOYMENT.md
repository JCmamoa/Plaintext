# Guia de Implantação & Publicação — Gestor AI Analytics

---

## 1. Publicação Instantânea para Recrutadores (Gratuita)

### A) GitHub Pages (Showcase Interativo Estático)
1. Acesse o repositório no GitHub: **Settings → Pages**.
2. Em **Build and deployment**, selecione **Deploy from a branch**.
3. Escolha a branch **`main`** e a pasta **`/docs`**, depois clique em **Save**.
4. Em ~1 minuto o painel interativo estará disponível em:
   `https://jcmamoa.github.io/Plaintext/`

### B) Streamlit Community Cloud (Aplicação Interativa com Chat ao Vivo)
1. Acesse [share.streamlit.io](https://share.streamlit.io) e clique em **New app**.
2. Selecione o repositório **`JCmamoa/Plaintext`**, branch **`main`**, e arquivo principal **`frontend/app.py`**.
3. O deploy instalará automaticamente [`requirements.txt`](../requirements.txt) da raiz e rodará o frontend com **Modo Demo Integrado** (`STANDALONE_MODE=auto`) sem exigir banco externo ou API keys.
4. *(Opcional)* Para habilitar LLM real na nuvem, adicione em **Advanced settings → Secrets**:
   ```toml
   PRIMARY_LLM_PROVIDER = "openai"
   PRIMARY_LLM_MODEL = "gpt-4o-mini"
   PRIMARY_LLM_API_KEY = "sk-..."
   ```

---

## 2. Docker Compose (Ambiente Completo de Produção/Local)

```bash
cp .env.example .env
docker compose up --build -d
```

Serviços iniciados:
- `postgres` (`postgres:16-alpine`) — porta `5432`, inicializado com [`db/init.sql`](../db/init.sql)
- `redis` (`redis:7-alpine`) — porta `6379`
- `backend` (FastAPI + Uvicorn) — porta `8000`
- `frontend` (Streamlit + Plotly) — porta `8501`

---

## 3. Variáveis de Ambiente (`.env`)

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `DATABASE_URL` | `""` | Connection string PostgreSQL (vazio usa SQLite RO local) |
| `SQLITE_PATH` | `gestor_analytics.db` | Caminho do arquivo SQLite local |
| `DB_QUERY_TIMEOUT_MS` | `5000` | Timeout de consulta SQL em milissegundos |
| `DB_MAX_ROWS` | `500` | Limite máximo de linhas retornadas |
| `REDIS_URL` | `""` | URL Redis (vazio usa cache em memória TTL) |
| `CACHE_TTL_SECONDS` | `300` | Expiração padrão do cache de consultas |
| `RATE_LIMIT_REQUESTS` | `30` | Máximo de requisições por janela e sessão |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Janela do rate limiter em segundos |
| `SESSION_BUDGET_USD` | `0.50` | Orçamento máximo por sessão em USD |
| `MAX_QUERY_LENGTH` | `1000` | Tamanho máximo da pergunta em caracteres |
| `PRIMARY_LLM_PROVIDER` | `mock` | `mock`, `openai` ou `anthropic` |
| `PRIMARY_LLM_MODEL` | `gpt-4o-mini` | Modelo principal |
| `PRIMARY_LLM_API_KEY` | `""` | Chave do provedor principal |
| `FALLBACK_LLM_PROVIDER` | `mock` | `mock`, `openai` ou `anthropic` |
| `FALLBACK_LLM_MODEL` | `gpt-4o-mini-fallback` | Modelo de contingência |
| `LLM_MAX_RETRIES` | `2` | Tentativas antes do failover para o LLM fallback |
| `API_URL` | `http://localhost:8000` | Endpoint consumido pelo Streamlit |
| `STANDALONE_MODE` | `auto` | `auto` (usa API ou embutido), `true` (embutido) ou `false` (REST estrito) |
