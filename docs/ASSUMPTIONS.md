# Assumptions & Input Defaults

Because the project inputs were provided as template placeholders, the following sensible production defaults have been selected and recorded here. Every component sits behind a Python interface (`app/core/interfaces.py`) and is driven by configuration (`app/core/config.py` / `.env`), so changing any of these assumptions does not require rewriting core logic.

## Selected Defaults

| Input | Chosen Default | Rationale |
|---|---|---|
| **Docs source** | Local Markdown / MDX folder (`data/docs/`) behind a `DocumentLoader` interface | Deterministic, version-controlled, fast to test locally; `SitemapLoader` and `CMSApiLoader` can implement the same `DocumentLoader` protocol without touching chunking or indexing. |
| **Corpus size and growth** | 2,000 pages (~20,000 chunks), +100 pages/month | Fits comfortably in a single PostgreSQL + pgvector instance (HNSW index in < 200 MB RAM) with sub-50 ms retrieval latency for years of growth. |
| **Languages** | English only (`english` text search config) | Enables English stemming/stopword handling for FTS/BM25 and fast English-optimized dense embeddings (`BAAI/bge-small-en-v1.5`), while keeping `BAAI/bge-reranker-v2-m3` ready if multilingual docs are added later. |
| **Existing stack & hosting** | Python 3.12 + FastAPI + Pydantic v2 backend, PostgreSQL 17, Next.js-compatible web frontend (`web/`), AWS / Docker Compose | Aligns directly with the default stack and supports single-container API + managed Postgres (RDS) or Docker Compose deployment. |
| **LLM and embeddings** | Hybrid-ready: local ONNX embeddings (`BAAI/bge-small-en-v1.5`, 384d) and cross-encoder reranker (`BAAI/bge-reranker-v2-m3` / ONNX fallback) by default, with OpenAI-compatible hosted API adapters | Zero external API keys or network calls needed for retrieval and CI; can flip `EMBEDDING_PROVIDER=openai` or `LLM_PROVIDER=openai` via `.env`. |
| **Monthly budget** | \$300/month | Comfortably covers a managed Postgres instance (~100–150/mo), API compute (~50–80/mo), and hosted LLM tokens/monitoring (~70–150/mo). |
| **Latency target** | Search p95 < 800 ms; first answer token < 2 s | Achievable with local/in-process ONNX embeddings (~15–30 ms), Postgres hybrid search (~20–50 ms), and bounded top-K cross-encoder reranking (~100–350 ms). |
| **Access control** | Per-role RBAC (`allowed_roles: list[str]`, default `["public"]`) | Enforces permission filtering at the database query level (`WHERE allowed_roles && user_roles`) before fusion/reranking/caching, preventing unauthorized leakage. |
| **Data residency** | Internal / role-restricted docs (`allowed_roles != ["public"]`) must stay within infrastructure when `SELF_HOSTED_ONLY=true`; public docs have no restriction | Running local ONNX embeddings and local reranker ensures Phase 1 indexing and retrieval transmit zero document bytes outside the host. |

## Environment & Local Dev Database Assumption

- **Production / Docker (`docker-compose.yml`)**: Uses PostgreSQL 17 with `pgvector` and evaluates ParadeDB `pg_search` (BM25) vs native PostgreSQL `tsvector` + `ts_rank_cd` + `pg_trgm`.
- **Local Windows Dev / CI without Docker**: When Docker or native PostgreSQL is unavailable on the developer workstation, a local Node-hosted `@electric-sql/pglite` + `@electric-sql/pglite-socket` TCP PostgreSQL server (with real PostgreSQL wire protocol, real `pgvector` extension, and real `tsvector`/`ts_rank_cd`) provides an authentic PostgreSQL database target for `psycopg` without mocking SQL or vector math.
