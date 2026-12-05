# Risk Register and Troubleshooting Playbook (`docs/RISKS.md`)

## Risk Register

### 1. Hallucination and Unsupported Citations
- **Symptom**: Generated answers state facts, numbers, or CLI flags absent from retrieved chunks, or cite a `chunk_id` that does not support the sentence.
- **Cause**: Weak retrieval context, high LLM temperature, missing strict grounding instructions, or unvalidated inline citations.
- **Detection**: Faithfulness score < 0.90 in DeepEval; citation-validity deterministic checker flagging unknown/mismatched `chunk_id`s; manual 20-sample spot-check audit.
- **Prevention**: Temperature `0.0`, strict system prompt grounding answers *only* in numbered context blocks, "I don't know" refusal threshold tuned on golden set, deterministic citation-ID validator before finalizing response.
- **Fix**: Tighten refusal score threshold, lower `max_tokens`, add post-generation NLI/claim-level citation verification, or drop unsupported sentences.
- **Fallback**: Return ranked search results directly without synthesized prose when faithfulness/citation validation fails.

---

### 2. Right Document Not Retrieved or Ranked Too Low
- **Symptom**: Recall@5 < 0.85 or MRR drops; relevant doc sits at rank 12+ or is absent from top-20.
- **Cause**: Strict boolean AND FTS drops queries with one missing/typo word; exact error codes (`ERR_AUTH_403`) get split by stemmer; bi-encoder blurs subtle distinctions.
- **Detection**: `eval/run_retrieval_eval.py` category breakdown (`exact_term`, `error_code`, `paraphrase`, `typo`, `multi_page`) and `failures_at_5` diagnostics; empty-retrieval rate metric.
- **Prevention**: Weighted `tsvector` (`A`=title, `B`=section, `C`=content) + OR-fallback `tsquery` + `pg_trgm` `word_similarity` + exact code `ILIKE` boost + RRF (`k=60`) + cross-encoder reranking.
- **Fix**: Tune `RETRIEVAL_KEYWORD_TOP_K` / `RETRIEVAL_DENSE_TOP_K`, adjust `keyword_weight` vs `dense_weight` in RRF, add query synonym/acronym expansion, or enable ParadeDB BM25 (`ENABLE_PARADEDB_BM25=true`).
- **Fallback**: Surface top-10 hybrid results directly in UI so users can scan matching sections.

---

### 3. Chunks That Split Tables or Code, or Lose Context
- **Symptom**: Retrieved chunks contain half a Markdown table without headers, broken fenced code blocks, or an isolated paragraph ("Set this to true") with no topic context.
- **Cause**: Naive character/token sliding-window chunking.
- **Detection**: Unit test `test_never_splits_code_blocks_or_tables`; inspecting retrieved chunks in `failures_at_5` or user thumbs-down traces.
- **Prevention**: `HeadingAwareChunker` parses atomic code/table blocks (never splits inside them), tracks heading stack, and prepends `[Doc: {title} | Section: {heading_path}]` to every chunk.
- **Fix**: Raise `CHUNK_MAX_TOKENS` for wide reference tables or switch to parent-child chunking (retrieve child, return parent).
- **Fallback**: Return the full section or parent document URL alongside the chunk excerpt.

---

### 4. Stale, Deleted, Duplicate, or Contradictory Docs
- **Symptom**: Search returns deleted pages, duplicate copies across versions (`v1` vs `v2`), or conflicting instructions.
- **Cause**: Missing deletion pruning during re-index; no `content_hash` diffing; deprecated `v1` docs not tagged or down-ranked.
- **Detection**: Integration test verifying `deleted` count after file removal; duplicate `doc_id`/URL alerts; user thumbs-down tagged "outdated".
- **Prevention**: `IncrementalIndexer` computes SHA-256 `content_hash` over body + metadata + permissions, atomically replaces chunks inside a DB transaction, prunes deleted `doc_id`s, and stores `version` + `deprecated` metadata.
- **Fix**: Default search filters or metadata boost preferring `version='v2'` and flagging `deprecated=true` docs in Phase 2 prompts.
- **Fallback**: Trigger full clean re-index (`TRUNCATE documents CASCADE` + `ingest`) or blue/green table swap.

---

### 5. Embedding Model Change Forcing Full Re-Index
- **Symptom**: Vector similarity collapses or SQL raises `different vector dimensions` after updating `EMBEDDING_MODEL`.
- **Cause**: Vectors from different embedding models live in incompatible geometric spaces.
- **Detection**: Schema dimension check on startup; sharp drop in dense Recall@5 on CI golden set run.
- **Prevention**: Store `embedding_model` and `index_version` in trace/metadata; keep `EmbeddingProvider` behind config.
- **Fix**: Run Phase 3 blue/green re-indexing into a new table/schema (`chunks_v2`), validate golden set gate, then atomically swap alias/view.
- **Fallback**: Roll back `.env` to previous `EMBEDDING_MODEL` and point traffic back to blue table.

---

### 6. Prompt Injection and Permission Leaks (Including Through Cache)
- **Symptom**: A `public` caller receives text or answers derived from `[admin]` or `[support]` docs, or a malicious instruction inside a doc hijacks LLM behavior.
- **Cause**: Filtering permissions *after* vector top-K or *after* LLM generation; cache keys omitting `roles`; treating retrieved text as trusted system instructions.
- **Detection**: Permission-filter integration tests across all 4 modes; Phase 2 injection test suite; cache-isolation security tests.
- **Prevention**: Push `WHERE allowed_roles && %s::text[]` into every SQL query before `LIMIT`; strip wildcard `*` roles; include sorted `roles` hash + `index_version` in every cache key; wrap retrieved chunks in inert XML/data delimiters and instruct LLM to ignore instructions inside `<doc>` blocks.
- **Fix**: Purge cache immediately (`index_version` bump), revoke compromised keys, tighten role parsing.
- **Fallback**: Disable cache (`CACHE_ENABLED=false`) and fall back to DB-filtered search only.

---

### 7. Latency and Cost Spikes, Provider Outage, Rate Limits
- **Symptom**: Search p95 > 800 ms, TTFT > 2 s, HTTP 429/503 from hosted LLM/embedding API, or unexpected monthly bill spike.
- **Cause**: Unbounded `reranker_top_k` on CPU, missing HTTP timeouts, traffic burst hitting upstream rate limits, or long unthrottled LLM prompts.
- **Detection**: Stage-level `timings_ms` histograms (`embed`, `keyword`, `dense`, `fusion`, `rerank`), Prometheus error counters, per-request token/cost trace alerts.
- **Prevention**: Strict `MAX_QUERY_LENGTH`, bounded `RERANKER_TOP_K=20`, local ONNX models (`SELF_HOSTED_ONLY=true` zero API cost for retrieval), rate limiting, and LLM request timeouts.
- **Fix**: Switch heavy reranker (`bge-reranker-v2-m3`) to INT8 or `ms-marco-MiniLM-L-6-v2` / `jina-reranker-v1-turbo-en`, enable query caching, or reduce `reranker_top_k` to `10`.
- **Fallback**: Degrade gracefully to `hybrid` (no reranker) for latency spikes, and return search-only results when LLM times out or fails.

---

### 8. Biased or Unreliable LLM Judge & Golden Set Mismatch
- **Symptom**: Automated faithfulness >= 0.95 while human users report wrong answers, or golden set passes while live production thumbs-down climbs.
- **Cause**: LLM judge favors verbose/confident answers or uses the same model family as the generator; synthetic golden queries don't match real user phrasing.
- **Detection**: Weekly 20-sample human spot-check calibration vs automated judge; comparing live query logs against golden set categories.
- **Prevention**: Mark synthetic queries `generated=true, reviewed=false` until human review; use distinct judge prompt/rubric; continuously sample real production thumbs-down queries into the golden set.
- **Fix**: Recalibrate judge prompt with explicit negative examples and replace synthetic queries with anonymized real user queries.
- **Fallback**: Rely on deterministic checks (citation validity, retrieval Recall@5, refusal calibration) while recalibrating the judge.

---

### 9. Overfitting to the Golden Set
- **Symptom**: Tuning RRF weights, chunk sizes, and refusal thresholds boosts `dev` Recall@5 to 0.98 while `held_out` or live queries drop below 0.80.
- **Cause**: Repeatedly adjusting heuristics against the entire evaluation dataset.
- **Detection**: Divergence > 0.05 between `--split dev` and `--split held_out` in `eval/run_retrieval_eval.py`.
- **Prevention**: Maintain a strict `held_out` split (`eval/golden_set.json`) untouched during parameter tuning; run CI gate on both `dev` and `held_out`.
- **Fix**: Revert over-specialized regex/weight rules and tune only generalizable mechanisms (chunking, BM25, reranker).
- **Fallback**: Refresh `held_out` split from recent production queries.

---

### 10. Vector Filtering That Returns Too Few Results
- **Symptom**: Queries for selective roles (e.g., `["support"]` owning 3% of chunks) return 0–2 dense results even when matching chunks exist.
- **Cause**: HNSW graph traversal stops after visiting `ef_search` (default 40) nodes that mostly fail the `WHERE allowed_roles && ...` post-filter.
- **Detection**: `dense` candidate count < `top_k` when `roles=["support"]` or `filters.version="v1"`.
- **Prevention**: Set `SET LOCAL hnsw.ef_search = 100;` and `SET LOCAL hnsw.iterative_scan = relaxed_order;` (`pgvector >= 0.8.0`), plus hybrid keyword fallback which uses exact GIN index filtering.
- **Fix**: Increase `hnsw.ef_search` (e.g., 200) or over-fetch dense candidates; if selective tenant filters dominate, partition or switch to Qdrant pre-filtered HNSW.
- **Fallback**: Keyword GIN + exact SQL filter guarantees 100% recall of filtered rows even if HNSW under-returns.

---

### 11. Scale Limits of Chosen Store (PostgreSQL + pgvector)
- **Symptom**: HNSW index exceeds available Postgres `shared_buffers` / RAM, causing disk I/O thrashing and dense p95 > 200 ms, or write vacuum locks slow ingestion.
- **Cause**: Corpus grows well beyond initial 2,000-page / 20k-chunk assumption (e.g., > 500k–1M chunks).
- **Detection**: `pg_relation_size('idx_chunks_embedding_hnsw')` approaching instance RAM; `timings_ms.dense` p95 > 150 ms.
- **Prevention**: Compact 384d embeddings (`BAAI/bge-small-en-v1.5`), incremental hash-skipping, monitoring index size & query `EXPLAIN ANALYZE`.
- **Fix**: Enable `halfvec` (float16) quantization in `pgvector` (halves HNSW RAM) or upgrade RDS RAM tier.
- **Fallback**: Implement `QdrantDocumentStore` behind `DocumentStore` interface and migrate vector search off Postgres without changing API or chunking.

---

## "If We Are Stuck" Playbook

```mermaid
flowchart TD
    Start["Symptom Observed"] --> Q1{"Which symptom?"}

    Q1 -- "Low Recall<br/>(R@5 < 0.85)" --> R1["1. Run eval/run_retrieval_eval.py<br/>Inspect failures_at_5 by category"]
    R1 --> R2{"Keyword or Dense<br/>missing the doc?"}
    R2 -- "Both miss" --> R3["Check chunker: inspect chunks table<br/>for split tables/missing headings.<br/>Try CHUNK_MAX_TOKENS or parent-child."]
    R2 -- "Dense misses<br/>(paraphrases)" --> R4["Test bge-base/large-en-v1.5 or<br/>raise RETRIEVAL_DENSE_TOP_K=50.<br/>Check hnsw.iterative_scan."]
    R2 -- "Keyword misses<br/>(codes/typos)" --> R5["Check search_tsv + pg_trgm.<br/>Switch to ParadeDB BM25<br/>(ENABLE_PARADEDB_BM25=true)."]
    R2 -- "Individual OK,<br/>RRF drops rank" --> R6["Adjust RRF weights/k or switch<br/>to cross-encoder reranker / DBSF."]

    Q1 -- "Low Faithfulness<br/>(< 0.90)" --> F1["1. Check context_recall first:<br/>is right chunk in prompt?"]
    F1 -- "No" --> R1
    F1 -- "Yes" --> F2["2. Inspect 20 failing answers:<br/>hallucination vs bad citation vs weak refusal."]
    F2 --> F3["Try one change: lower temp=0,<br/>raise refusal threshold, strip stale/v1 docs,<br/>or add deterministic claim validator."]
    F3 --> F4["Still < 0.90? Upgrade LLM model<br/>via LLM_PROVIDER config."]

    Q1 -- "Slow<br/>(search p95 > 800ms)" --> S1["Inspect timings_ms breakdown<br/>(embed / keyword / dense / rerank)"]
    S1 -- "rerank > 400ms" --> S2["Lower RERANKER_TOP_K (20 -> 10),<br/>use INT8 or MiniLM/Jina-turbo,<br/>or disable reranker on simple queries."]
    S1 -- "embed > 150ms" --> S3["Warm model on startup, batch/cache,<br/>or move to dedicated TEI/GPU service."]
    S1 -- "db > 150ms" --> S4["Run EXPLAIN ANALYZE on chunks;<br/>tune HNSW ef_search or move to Qdrant."]

    Q1 -- "Expensive<br/>(> budget)" --> C1["Check token & API call traces"]
    C1 --> C2["Enable role-scoped query cache;<br/>trim context chunks top_k (8 -> 5);<br/>route retrieval to local ONNX ($0/query);<br/>use smaller LLM for simple FAQs."]
```

### Switch Trigger Thresholds (When to Replace a Component)
1. **Switch Native FTS -> ParadeDB BM25 (`pg_search`)**: When `keyword` Recall@5 < 0.75 on exact/multi-term docs or `keyword` p95 > 120 ms at >50k chunks.
2. **Switch `BAAI/bge-reranker-v2-m3` -> `jina-reranker-v1-turbo-en` / `ms-marco-MiniLM-L-6-v2`**: When CPU `rerank` p95 exceeds 450 ms (pushing total search p95 > 800 ms) and GPU is outside budget.
3. **Switch `pgvector` -> Qdrant**: When corpus exceeds ~500k chunks, HNSW index exceeds 50% of Postgres RAM, or selective RBAC filtering degrades `dense` p95 > 200 ms.
4. **Switch Local ONNX -> Dedicated Inference / Hosted API**: When concurrent query QPS saturates API worker CPU (>70% sustained) and latency breaches SLA.
