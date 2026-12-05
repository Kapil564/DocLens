---
doc_id: caching/edge-cache
title: Edge Caching and Cache Invalidation
version: v2
allowed_roles: [public]
url: /docs/caching/edge-cache
---

# Edge Caching and Cache Invalidation

Read-only `GET` responses and public search queries can be cached at the regional edge for up to 300 seconds using surrogate keys (`Surrogate-Key` headers).

## Role-Aware Cache Key Isolation

Never share cache entries across distinct RBAC permission sets. NimbusCloud computes cache keys from `(normalized_query, top_k, mode, sorted_roles_hash, index_version)` so an `admin` response can never leak to a `public` caller.

## Instant Purge on Re-Index

Whenever incremental ingestion updates or deletes a document, the indexer increments `index_version` and emits a tag purge (`POST /v2/cache/purge`) so stale or deleted documentation is evicted within 500 ms.
