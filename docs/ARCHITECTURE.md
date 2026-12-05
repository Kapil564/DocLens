# System Architecture

## Overview

The Hybrid RAG Search Platform indexes site documentation into PostgreSQL (`pgvector` + full-text / BM25), serves permission-aware hybrid retrieval over FastAPI (`POST /search`), and streams citation-grounded answers (`POST /ask`) with prompt-injection defenses, refusal thresholds, conflict detection, PII-safe logging, search fallback, and user feedback (`POST /feedback`) via the Search UI (`web/`). Every major dependency sits behind a Python `Protocol` in [interfaces.py](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/app/core/interfaces.py) and is wired via [config.py](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/app/core/config.py).

## Architecture Diagram

```mermaid
flowchart LR
    subgraph Ingestion ["Offline / Incremental Ingestion"]
        Source["Markdown / MDX Folder<br/>(DocumentLoader)"] --> Parser["MarkdownDocumentParser<br/>(Clean + SHA-256 Hash)"]
        Parser --> Diff{"content_hash<br/>changed?"}
        Diff -- "No" --> Skip["Skip (Unchanged)"]
        Diff -- "Yes / New" --> Chunker["HeadingAwareChunker<br/>(Preserves Tables & Code)"]
        Chunker --> EmbedDoc["EmbeddingProvider<br/>(BAAI/bge-small-en-v1.5 ONNX)"]
        EmbedDoc --> Upsert["PostgresDocumentStore<br/>(Atomic Upsert + Cascade Delete)"]
    end

    subgraph Storage ["PostgreSQL 17 + pgvector"]
        DocsTbl[("documents<br/>doc_id, content_hash,<br/>allowed_roles, version")]
        ChunksTbl[("chunks<br/>embedding VECTOR(384) HNSW,<br/>search_tsv GIN, content_trgm GIN")]
        FeedbackTbl[("feedback<br/>request_id, rating, comment")]
        DocsTbl -- "1:N ON DELETE CASCADE" --> ChunksTbl
    end

    Upsert --> DocsTbl
    Upsert --> ChunksTbl

    subgraph Retrieval ["Online Retrieval (POST /search & POST /ask)"]
        UI["Search UI (web/)<br/>or API Caller"] --> GuardIn["Input Guardrail +<br/>PII-Safe Logger"]
        GuardIn --> KW["Keyword Search<br/>(Weighted FTS + Trigram + Code)"]
        GuardIn --> EmbedQ["Embed Query"] --> Dense["Dense Search<br/>(pgvector HNSW)"]
        KW -- "WHERE allowed_roles && roles" --> RRF["Reciprocal Rank Fusion (k=20)"]
        Dense -- "WHERE allowed_roles && roles" --> RRF
        RRF --> Rerank["Optional Cross-Encoder Reranker"]
    end

    ChunksTbl --> KW
    ChunksTbl --> Dense

    subgraph Generation ["Grounded Answering & Guardrails (POST /ask)"]
        Rerank --> Sanitize["Doc Injection Sanitizer +<br/>Outdated/Conflict Detector"]
        Sanitize --> Gate{"Evidence<br/>Sufficient?"}
        Gate -- "No" --> Refuse["Refuse: I don't know"]
        Gate -- "Yes" --> LLM["LLMProvider SSE Stream<br/>(Timeout = llm_timeout_s)"]
        LLM -- "Timeout / Error" --> Fallback["Fallback: Ranked Sources Only"]
        LLM -- "Tokens" --> CiteVal["Deterministic Citation<br/>Validator ([chunk_id])"]
        CiteVal --> SSE["SSE: sources -> token -> done"]
    end

    UI -- "POST /feedback" --> FeedbackTbl
```

## Data Model

Defined in [001_init.sql](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/migrations/001_init.sql) and [002_feedback.sql](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/migrations/002_feedback.sql):

- **`documents`**: Source-of-truth document registry keyed by `doc_id`. Stores `source_url`, `title`, `version`, `allowed_roles TEXT[]`, `content_hash` (SHA-256 over body + metadata + permissions), `metadata JSONB`, and timestamps.
- **`chunks`**: Retrieval units keyed by deterministic `chunk_id` (`{doc_id}#{chunk_index}`) referencing `documents(doc_id) ON DELETE CASCADE`. Stores `section`, `heading_path TEXT[]`, `allowed_roles TEXT[]` (`GIN`), `embedding VECTOR(384)` (`HNSW`), `search_tsv TSVECTOR` (`GIN`), and `content` (`GIN gin_trgm_ops`).
- **`feedback`**: Stores user thumbs-up/down ratings keyed by `feedback_id`, linked to `request_id`, with PII-redacted `query` and `comment` plus `selected_chunk_ids`.

## Guardrails & Boundary Enforcement

1. **Permission enforcement**: `WHERE allowed_roles && %s::text[]` is pushed into both SQL queries prior to fusion and reranking (`*` wildcard roles are stripped).
2. **Untrusted data boundary**: `sanitize_document_text` filters instruction-hijack directives planted inside docs and escapes `</doc>`/`</retrieved_docs>` tags before wrapping chunks inside XML `<doc>` data blocks.
3. **Outdated / conflicting docs**: `detect_conflicts_and_outdated` sorts current (`v2`, non-deprecated) chunks ahead of `v1`/`deprecated` chunks and surfaces explicit `ConflictNotice` warnings.
4. **PII-safe logging**: `PIIRedactingFilter` and `redact_pii` mask emails, API keys (`nb_live_`, `nb_test_`, `nb_svc_`, `sk_`, `whsec_`), Bearer tokens, cards, SSNs, and phone numbers in logs and stored feedback.
5. **100% Citation validity**: `validate_citations` verifies every `[chunk_id]` against retrieved chunks and strips ungrounded sentences if an invalid citation is emitted.
6. **Fail-safe fallback**: LLM timeouts or HTTP errors transition cleanly to `status="fallback_search"`, returning the ranked retrieval chunks instead of failing the request.
