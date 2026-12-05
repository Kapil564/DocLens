# Hybrid RAG Search for Site Docs

A production-grade hybrid retrieval-augmented generation (RAG) search platform built with Python, FastAPI, Pydantic v2, PostgreSQL (`pgvector` + full-text / BM25), Reciprocal Rank Fusion (RRF), and cross-encoder reranking.

## Features

### Phase 1 (Retrieval Foundation)
- **Heading-aware Markdown ingestion**: Preserves code blocks and tables, attaches hierarchical section breadcrumbs, URLs, versions, role permissions, and SHA-256 content hashes.
- **Incremental re-indexing**: Inserts new docs, updates modified docs (by `content_hash`), skips unchanged docs, and deletes removed docs.
- **Hybrid retrieval**: PostgreSQL `pgvector` dense cosine search + weighted PostgreSQL full-text search (with optional ParadeDB `pg_search` BM25) + Reciprocal Rank Fusion (RRF) + ONNX cross-encoder reranking.
- **Permission-aware search**: Row-level `allowed_roles` filtering pushed down into database queries before fusion and reranking.
- **`POST /search` API**: Returns ranked chunks with per-stage ranks and scores (`keyword`, `dense`, `fused`, `rerank`) plus timing metadata.

### Phase 2 (Grounded Answers & Guardrails)
- **`POST /ask` streaming (SSE) & JSON**: Grounds answers strictly in retrieved chunks with inline `[chunk_id]` citations validated deterministically against retrieved source IDs.
- **Tuned refusal gate**: Returns `"I don't know"` when evidence is weak, with thresholds tuned on the golden set `dev` split and verified on `held_out`.
- **Conflict & outdated doc handling**: Prioritizes current (`v2`) docs over deprecated (`v1`) docs and emits explicit conflict notices.
- **Security & resilience**: Prompt-injection filtering on both user queries and retrieved docs, input length limits, PII-redacted logging (`redact_pii`), and automatic fallback to search results on LLM timeout/error.
- **Search UI & feedback**: Accessible Search UI (`web/`, served at `GET /`) with live streaming answers, clickable source citations, and thumbs up/down feedback persisted via `POST /feedback`.

## Quickstart (Local Dev without Docker)

```bash
# 1. Install dependencies
uv sync
npm install

# 2. Start local PostgreSQL + pgvector (PGlite socket server)
npm run db:start

# 3. Apply migrations & ingest documentation corpus
uv run python -m app.ingestion.cli migrate
uv run python -m app.ingestion.cli ingest --path data/docs

# 4. Run tests & retrieval evaluation
uv run pytest -v
uv run python -m eval.run_retrieval_eval

# 5. Start API server
uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

## Quickstart (Docker Compose)

```bash
docker compose up --build
```

## Documentation

- [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md) — Input defaults and environment assumptions
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System architecture and data model
- [docs/DECISIONS.md](docs/DECISIONS.md) — Architectural decision records and exit plans
- [docs/RISKS.md](docs/RISKS.md) — Risk register and "If we are stuck" playbook
