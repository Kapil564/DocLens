# Architectural Decisions (`docs/DECISIONS.md`)

Every component below is wrapped behind a Python `Protocol` in [interfaces.py](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/app/core/interfaces.py) and selected via environment configuration in [config.py](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/app/core/config.py).

---

## 1. Ingestion

- **What we implemented**: `MarkdownFolderLoader` + `MarkdownDocumentParser` + `IncrementalIndexer` computing a SHA-256 `content_hash` over body, title, version, metadata, and `allowed_roles`, performing insert/update/skip/delete reconciliation against PostgreSQL.
- **Why**: Tied to our default source (`data/docs/` Markdown folder, ~2,000 pages, +100/month). Incremental hashing avoids re-embedding unchanged pages and keeps updates/deletions consistent without full rebuilds.
- **Alternatives**:
  1. *Sitemap + HTML scraper (`httpx` + `trafilatura`)* — **Pros**: works directly against live rendered sites without repo access. **Cons**: fragile CSS selectors, nav/footer boilerplate noise, slower crawls. **Choose when**: docs live only in an external static site or third-party host.
  2. *Headless CMS webhook/API pull (Contentful/Sanity/Notion)* — **Pros**: real-time push on publish, structured fields. **Cons**: vendor lock-in and rate limits. **Choose when**: non-technical writers edit exclusively in a CMS.
- **Failure modes**: Malformed YAML frontmatter silently dropping `allowed_roles`; stale orphaned docs if `prune_deleted=False`.
- **Detection**: `IngestionReport.errors` count; unit test `test_parser_strips_comments_and_hashes_permissions`; integration test checking `deleted` count after file removal.
- **Exit plan**:
  - *Signals*: Docs move to CMS or multi-site HTML crawl.
  - *Switch*: Implement `SitemapLoader` or `CMSApiLoader` satisfying `DocumentLoader` without altering parser, chunker, or store.
  - *Re-index*: Required only if `doc_id` naming convention changes; `rollback` via git tag + snapshot restore.

---

## 2. Chunking (Fixed-Size vs Heading-Aware vs Parent-Child)

- **What we implemented**: `HeadingAwareChunker` (`max_tokens=450`, `min_tokens=80`, `overlap_tokens=50`) that parses Markdown into atomic blocks, keeps fenced code blocks and pipe tables intact, tracks the active heading stack, and prepends `[Doc: Title | Section: Path]`.
- **Why**: Technical site docs rely heavily on API tables, error code tables, and multi-line code snippets. Splitting mid-table or mid-code destroys retrieval relevance and causes generation hallucinations.
- **Alternatives**:
  1. *Fixed-size character/token sliding window* — **Pros**: trivial implementation, predictable chunk count. **Cons**: cuts code blocks, tables, and headings in half; drops section context. **Choose when**: unstructured plain-text prose without headings or tables.
  2. *Parent-child hierarchical chunking* — **Pros**: retrieves narrow 150-token child chunks for high vector precision while expanding to 800-token parent sections for LLM context. **Cons**: double storage/join complexity, more complex citation mapping. **Choose when**: long narrative manuals (>3,000 words/page) suffer low context recall despite small-chunk hits.
- **Failure modes**: Single giant table or code block exceeding `max_tokens`; tiny stub sections below `min_tokens`.
- **Detection**: Unit test `test_never_splits_code_blocks_or_tables`; monitoring `chunk.token_count` p99 distribution and Recall@5 on table/code queries.
- **Exit plan**:
  - *Signals*: Multi-paragraph conceptual queries miss surrounding context (`context_recall < 0.85`).
  - *Switch*: Add `ParentChildChunker` implementing `Chunker` and store `parent_chunk_id` in `chunks.metadata`.
  - *Re-index*: Full re-index required (`content_hash` or chunker version bump); rollback by restoring previous `chunks` table or blue/green index swap.

---

## 3. Embeddings (Self-Hosted vs Hosted API)

- **What we implemented**: Swappable `EmbeddingProvider` defaulting to local ONNX `BAAI/bge-small-en-v1.5` (384 dimensions, MIT license) via `fastembed` (`0.9.1`, Apache-2.0), with `OpenAIEmbeddingProvider` (`text-embedding-3-small`, 384d) and `HashEmbeddingProvider` (offline CI) behind the same interface.
- **Why**: Satisfies English-only 2,000-page scale within a \$300/month budget, meets search p95 < 800 ms without network round-trips, and guarantees `SELF_HOSTED_ONLY=true` data residency for internal/role-restricted docs.
- **Alternatives**:
  1. *Hosted API (`text-embedding-3-small` / Cohere `embed-v4`)* — **Pros**: zero local CPU/RAM load, strong general-domain quality, trivial scaling. **Cons**: per-token recurring cost, external network latency, sends doc text outside infrastructure. **Choose when**: corpus is >500k pages, multilingual, and no data residency restriction applies.
  2. *Larger self-hosted model (`BAAI/bge-large-en-v1.5`, 1024d or `bge-m3`)* — **Pros**: slightly higher semantic accuracy on nuanced queries. **Cons**: 3–4x slower CPU inference and 2.7x larger HNSW memory footprint. **Choose when**: GPU inference nodes are available and dense Recall@20 lags.
- **Failure modes**: CPU contention under concurrent query bursts; silent vector-space mismatch if `EMBEDDING_MODEL` changes without re-indexing.
- **Detection**: Embed stage p95 latency (`timings_ms.embed`); `eval/run_retrieval_eval.py` Recall@5 drop; dimension mismatch SQL error.
- **Exit plan**:
  - *Signals*: Dense Recall@20 < 0.80 on paraphrases, or CPU embed p95 > 150 ms under load.
  - *Switch*: Flip `EMBEDDING_PROVIDER=openai` (for public docs) or deploy dedicated ONNX/TEI embedding microservice.
  - *Re-index*: **Full re-index mandatory** whenever embedding model changes (blue/green table swap in Phase 3); rollback by switching env config + pointing alias back to blue table.

---

## 4. Storage (`pgvector` vs Qdrant vs Weaviate vs OpenSearch)

- **What we implemented**: Single-database PostgreSQL 17 + `pgvector` (`0.8.7` in local PGlite / `0.8.x` in Docker `pgvector/pgvector:pg17`) storing relational metadata, `allowed_roles TEXT[]`, `TSVECTOR` + `pg_trgm`, and `VECTOR(384)` HNSW index.
- **Why**: Existing stack already runs PostgreSQL on AWS; 2,000 pages (~20,000 chunks) at 384d takes < 50 MB of vector index memory; single ACID transaction keeps document deletion, permissions, keyword index, and vector index in lockstep.
- **Alternatives**:
  1. *Qdrant* — **Pros**: purpose-built Rust vector engine, native sparse+dense hybrid, fast payload filtering. **Cons**: second stateful cluster to operate/back up, eventual consistency risk between Postgres RBAC and Qdrant payloads. **Choose when**: corpus > 5M chunks or QPS > 500.
  2. *Weaviate* — **Pros**: built-in BM25 + vector hybrid, modular vectorizers. **Cons**: heavier JVM/Go operational footprint, redundant if Postgres is already mandatory. **Choose when**: multi-modal/multi-tenant SaaS needing dedicated vector clusters.
  3. *OpenSearch* — **Pros**: gold-standard Lucene BM25, aggregations, mature horizontal sharding. **Cons**: high RAM overhead (JVM heap), expensive managed AWS service against \$300/mo budget, weaker vector ergonomics than Qdrant/pgvector. **Choose when**: search traffic is log/analytics-heavy at tens of millions of docs.
- **Failure modes**: Post-filter HNSW recall collapse when `allowed_roles` matches < 5% of rows; HNSW memory pressure if corpus grows 50x.
- **Detection**: Integration test for selective role queries returning `< top_k` results; `timings_ms.dense` p95 > 150 ms; `EXPLAIN ANALYZE` showing sequential scan instead of HNSW.
- **Exit plan**:
  - *Signals*: Corpus exceeds ~500k chunks, dense p95 > 200 ms, or selective RBAC filtering drops recall despite `hnsw.iterative_scan = relaxed_order`.
  - *Switch*: Implement `QdrantDocumentStore` behind `DocumentStore` interface while keeping `documents` metadata in Postgres.
  - *Re-index*: Stream existing chunk text + embeddings into Qdrant collection (no re-embedding needed if dim/model unchanged); rollback by flipping `STORE_BACKEND=postgres`.

---

## 5. Keyword Search (BM25 Extension Evaluation vs Native Postgres FTS)

- **What we implemented**: Native PostgreSQL weighted `tsvector` (`A`=title, `B`=section, `C`=content) combining `websearch_to_tsquery` (strict phrase/AND), safe disjunctive `to_tsquery` (OR recall), `pg_trgm` `word_similarity` (typo tolerance), and exact error-code `ILIKE` boost — plus a config-gated `ParadeDB pg_search` BM25 query path (`ENABLE_PARADEDB_BM25=true`).
- **Evaluation of PostgreSQL BM25 Extensions**:
  - *ParadeDB (`pg_search`)*: Rust (`pgrx`) + Tantivy true BM25 index (`CREATE INDEX ... USING bm25`), actively maintained (v0.26–0.27 in 2026), **AGPL-3.0** (Community) / Commercial Enterprise (required for physical standby read-replica search). Not available in AWS RDS PostgreSQL or PGlite WASM.
  - *VectorChord-bm25 (`pg_tokenizer` + `vchord_bm25`)*: Block-Max WAND BM25 in Rust, **Apache-2.0 / PostgreSQL-compatible**, requires custom Docker image / self-managed Postgres (not on AWS RDS).
  - *Native `tsvector` + `ts_rank_cd(..., 32)` + `pg_trgm`*: Built into every PostgreSQL (AWS RDS, Aurora, PGlite). Not true BM25 (lacks IDF across corpus and saturation curve `k1/b`), which we mitigate with length normalization flag `32`, weighted fields (`A/B/C`), OR-fallback, and trigram similarity.
  - *Decision*: Ship native `tsvector + pg_trgm` as the universal default (works on RDS & PGlite) while keeping `ENABLE_PARADEDB_BM25=true` ready for self-hosted Docker (`paradedb/paradedb:latest-pg17`) if keyword precision degrades at scale.
- **Failure modes**: Strict AND returning 0 rows on verbose queries; unindexed `word_similarity` scanning linearly if table grows > 50k chunks.
- **Detection**: Keyword-only Recall@5 and p95 latency in `eval/run_retrieval_eval.py`.
- **Exit plan**:
  - *Signals*: Keyword p95 > 120 ms or exact-term/BM25 Recall@5 < 0.85 on larger corpus.
  - *Switch*: Deploy `paradedb/paradedb:latest-pg17` container, create BM25 index, set `ENABLE_PARADEDB_BM25=true`.
  - *Re-index*: Build BM25 index in-place via `CREATE INDEX CONCURRENTLY`; rollback by setting `ENABLE_PARADEDB_BM25=false`.

---

## 6. Fusion (RRF vs Weighted Score Fusion)

- **What we implemented**: Reciprocal Rank Fusion (`reciprocal_rank_fusion`, `rrf_k=60`) over keyword and dense ranked lists.
- **Why**: `ts_rank_cd` / BM25 scores (unbounded positive floats) and cosine similarity (`[0, 1]`) live on incomparable scales. RRF relies purely on rank positions, requires no per-corpus min-max calibration, and naturally promotes consensus chunks appearing in both lists.
- **Alternatives**:
  1. *Weighted linear score fusion (`alpha * norm(dense) + (1-alpha) * norm(kw)`)* — **Pros**: preserves score magnitude differences (e.g., an exact `ERR_429` match vs weak partial overlap). **Cons**: sensitive to min-max outlier distortion when result sets are small or empty. **Choose when**: we have labeled click/relevance data to tune `alpha` and distribution-based normalization (e.g., z-score / DBSF).
  2. *Learned ranker (LambdaMART / GBDT over stage features)* — **Pros**: optimal feature weighting across exact match, cosine, recency, and title hits. **Cons**: requires thousands of labeled query-doc pairs to train without overfitting. **Choose when**: production click logs reach >10k queries.
- **Failure modes**: An exact error-code keyword #1 hit can get tied/outscored by a mediocre dense #1 hit if `keyword_weight == dense_weight` and only one list returned it.
- **Detection**: Inspecting `stages.keyword`, `stages.dense`, and `stages.fused` in failing queries from `eval/run_retrieval_eval.py`.
- **Exit plan**:
  - *Signals*: Hybrid Recall@5 underperforms best single method (`keyword` or `dense`).
  - *Switch*: Tune `keyword_weight` / `dense_weight` or swap `reciprocal_rank_fusion` for calibrated Distribution-Based Score Fusion (DBSF) in `app/retrieval/fusion.py`.
  - *Re-index*: None required (query-time change only); instant rollback via config/PR revert.

---

## 7. Reranking (Cross-Encoder vs None)

- **What we implemented**: `RerankerProvider` interface with `FastEmbedRerankerProvider` (`Xenova/ms-marco-MiniLM-L-6-v2`, Apache-2.0, 80 MB ONNX as CPU default; `BAAI/bge-reranker-v2-m3-int8`, Apache-2.0, 570 MB ONNX evaluated as candidate) scoring top `reranker_top_k=8` fused candidates (passage truncated to 750 chars), plus `NoOpRerankerProvider` (`RERANKER_ENABLED=false`).
- **Why**: Bi-encoders compress a 450-token chunk into one 384d vector, losing fine-grained token interactions. On our 4-core CPU benchmark, `BAAI/bge-reranker-v2-m3-int8` took >3,000 ms/query (failing the <800 ms p95 SLA), whereas `Xenova/ms-marco-MiniLM-L-6-v2` improved `hybrid` MRR (`0.9200` -> `0.9283`) and nDCG@10 (`0.9196` -> `0.9254`) at `736.60 ms` p50 (`1872.41 ms` p95 on CPU).
- **Alternatives**:
  1. *No reranker (`RERANKER_ENABLED=false`, `hybrid` mode)* — **Pros**: p95 `48.97 ms` (well below 800 ms SLA), zero extra RAM, identical Recall@5 (`0.9700`) and Recall@20 (`1.0000`) on our golden set. **Cons**: slightly lower MRR (`0.9200` vs `0.9283`). **Choose when**: running on CPU-only containers under strict <800 ms p95 SLA.
  2. *GPU / TEI-hosted `BAAI/bge-reranker-v2-m3` or Cohere Rerank 3.5* — **Pros**: multilingual + higher ranking precision at ~50–120 ms p95. **Cons**: requires GPU instance or external paid API (outside `SELF_HOSTED_ONLY` / \$300 budget if GPU idle). **Choose when**: multilingual docs or GPU inference nodes are available.
- **Failure modes**: Reranker CPU latency exceeding 800 ms p95 under concurrent load; truncation clipping relevant tail lines beyond 750 chars.
- **Detection**: `timings_ms.rerank` p95 in `/search` responses and `eval/run_retrieval_eval.py` comparing `hybrid` vs `hybrid_rerank`.
- **Exit plan**:
  - *Signals*: `hybrid_rerank` p95 > 800 ms under target concurrency, or container OOMs.
  - *Switch*: Disable reranker via `RERANKER_ENABLED=false` (keeping `48.97 ms` p95 `hybrid`) or route `RerankerProvider` to a GPU TEI endpoint running `BAAI/bge-reranker-v2-m3`.
  - *Re-index*: None required (query-time only); instant rollback via env var.

---

## 8. LLM (Phase 2 — Hosted vs Self-Hosted vs Local Grounded)

- **What we implemented**: `LLMProvider` async streaming protocol in [interfaces.py](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/app/core/interfaces.py) with two concrete implementations in [llm_client.py](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/app/generation/llm_client.py):
  1. `ExtractiveGroundedLLMProvider` (`LLM_PROVIDER=local_grounded`, default) — zero-egress, deterministic sentence-level grounded synthesis using `BAAI/bge-small-en-v1.5` over sanitized `<doc>` XML blocks with strict `[chunk_id]` citations.
  2. `OpenAICompatibleLLMProvider` (`LLM_PROVIDER=openai`) — async `httpx` SSE streaming client supporting OpenAI, vLLM, and Ollama `/v1/chat/completions`, guarded by `SELF_HOSTED_ONLY` and `llm_timeout_s`.
- **Why**: Keeps offline CI/dev free with zero external API keys, guarantees zero hallucination in `local_grounded` mode, and allows single-env switching to a generative model (OpenAI/vLLM/Ollama) behind the exact same `<retrieved_docs>` prompt and `validate_citations` safety net.
- **Alternatives**:
  1. *Hosted frontier/mini LLM API (e.g., GPT-4o-mini / Gemini Flash)* — **Pros**: fluent abstractive prose synthesis across multi-page answers, low TTFT (<600 ms). **Cons**: external data transfer, recurring token cost, API outage exposure. **Choose when**: data residency allows hosted APIs and fluent abstractive rewriting is preferred over extractive grounded synthesis.
  2. *Self-hosted vLLM on GPU* — **Pros**: strict data residency with fluent generative prose. **Cons**: GPU instance cost (~$300–$800/mo exceeds \$300 budget alone). **Choose when**: compliance mandates zero external inference and GPU budget is approved.
- **Failure modes**: Prompt injection via retrieved docs, hallucinated citations, upstream timeout (>2s TTFT).
- **Detection**: DeepEval faithfulness (`>= 0.90`), citation validity (`100%` gate), correct-refusal rate (`>= 0.90`), fallback-to-search rate, and 20-sample human spot check.
- **Exit plan**: Swap `LLM_PROVIDER` / `LLM_BASE_URL` / `LLM_MODEL` in `.env` with zero re-indexing; `AskService` automatically degrades to `fallback_search` on upstream timeouts or HTTP errors.

---

## 9. Caching (Phase 3 Readiness)

- **What we plan**: Role-scoped cache keyed by `(normalized_query, top_k, mode, sorted_roles_hash, filters_hash, index_version)` with automatic invalidation by incrementing `index_version` on every `IncrementalIndexer.run()` mutation.
- **Why**: Prevents cross-role permission leakage and stale answers after doc updates/deletions.
- **Alternatives**:
  1. *Semantic vector cache (cache hit on cosine > 0.96)* — **Pros**: higher hit rate on paraphrases. **Cons**: dangerous false hits on error codes (`ERR_401` vs `ERR_403`) and complex RBAC key isolation. **Choose when**: high volume of repetitive FAQ phrasing with verified strict threshold.
  2. *HTTP CDN edge cache only* — **Pros**: zero app code. **Cons**: cannot safely vary on arbitrary user role lists without cache fragmentation or leak risk. **Choose when**: `all public` docs only.
- **Failure modes**: Permission leak via shared cache key; stale results after doc deletion.
- **Detection**: Cache-key isolation security tests; trace `cache_hit` + `index_version` audit.
- **Exit plan**: Disable via `CACHE_ENABLED=false` without re-indexing.

---

## 10. Evaluation (Ragas vs DeepEval)

- **What we implemented / planned**: Custom deterministic retrieval evaluator (`eval/run_retrieval_eval.py`) for Phase 1 (Recall@5, Recall@20, MRR, nDCG@10, p50/p95 latency) paired with **Ragas** (Apache-2.0) or **DeepEval** (Apache-2.0) for Phase 2/3 LLM-as-judge faithfulness, answer relevancy, and context precision/recall.
- **Comparison (`Ragas` vs `DeepEval`)**:
  - *Ragas* (Apache-2.0): Research-backed RAG metrics (faithfulness via NLI/claim decomposition, context precision/recall), lightweight Python runner, great for batch score tables. Less pytest-native ergonomics.
  - *DeepEval* (Apache-2.0): `pytest`-first assertions (`assert_test`), strong CI/CD regression gating, clean custom LLM judge hooks; includes optional Confident AI SaaS hooks (disabled locally).
  - *Choice*: Use deterministic `eval/metrics.py` for retrieval (zero LLM flakiness) and **DeepEval** (local `pytest` mode, zero SaaS telemetry) for Phase 2/3 CI gates, cross-checked with 20 hand-reviewed spot checks.
- **Failure modes**: LLM judge bias or verbosity preference; overfitting to the synthetic golden set.
- **Detection**: Hand-review 20-sample calibration table; separate `dev` vs `held_out` split metrics in `eval/golden_set.json`.
- **Exit plan**: Swap evaluator wrapper in `eval/` without touching `app/`.

---

## 11. UI (Phase 2 Implemented)

- **What we implemented**: Semantic, accessible vanilla HTML/CSS/JS Search UI in [index.html](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/web/index.html), [styles.css](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/web/styles.css), and [app.js](file:///c:/Users/vansh/Desktop/make-fun/hybrid-Rag/web/app.js) served at `GET /`, streaming `POST /ask` SSE frames, rendering clickable `[chunk_id]` citation chips, guardrail/conflict banners, ranked source cards, and thumbs-up/down feedback (`POST /feedback`).
- **Why**: Zero build-step overhead, strict CSP (`script-src 'self'`), zero `innerHTML` DOM sinks (`textContent` / programmatic DOM nodes only), and WCAG landmarks/labels/live-regions.
- **Alternatives**:
  1. *Standalone Next.js App Router frontend* — **Pros**: shares React component library with marketing site. **Cons**: separate Node SSR container & build pipeline. **Choose when**: integrating directly into an existing Next.js docs portal.
  2. *Drop-in Web Component widget* — **Pros**: embeds easily into Docusaurus/MkDocs. **Cons**: shadow DOM styling friction. **Choose when**: embedding as a floating search modal on static sites.
- **Failure modes**: XSS if retrieved markdown/HTML is rendered via `innerHTML`; broken citation links if `source_url` drifts.
- **Detection**: `test_ask_streaming_injection_refusal_and_feedback_e2e` checking CSP/`nosniff`/`DENY` headers, plus static check for dangerous DOM sinks.
- **Exit plan**: UI consumes stable JSON/SSE API contracts (`/search`, `/ask`, `/feedback`), so a Next.js frontend can replace `web/` with zero backend changes.
