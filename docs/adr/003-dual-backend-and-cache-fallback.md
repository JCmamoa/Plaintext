# ADR 003: Dual-Mode Persistence & Cache Fallback for Portable Deployment

- **Status:** Accepted
- **Context:** Recruiters and reviewers frequently inspect repositories without running a full multi-container PostgreSQL + Redis stack, while production deployments require distributed persistence and caching.
- **Decision:**
  1. **Database Abstraction (`backend/data/db_executor.py`)**: Uses PostgreSQL (`psycopg`) when `DATABASE_URL` is configured, and transparently initializes and queries a seeded read-only SQLite database (`db/seed_sqlite.py`) otherwise.
  2. **Cache Abstraction (`backend/resilience/cache.py`)**: Uses Redis when `REDIS_URL` is reachable, and seamlessly degrades to a thread-safe LRU/TTL in-memory cache with deterministic SHA-256 keys (`intent|language|query|filters`).
  3. **Frontend Embedded Mode (`frontend/app.py`)**: Communicates with FastAPI over REST when available and supports in-process `BackendAPIHandler` execution for single-container demos (e.g., Streamlit Community Cloud).
- **Consequences:** One-command Docker production parity AND zero-infrastructure live demo portability.
