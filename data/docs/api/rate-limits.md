---
doc_id: api/rate-limits
title: API Rate Limits and Quotas
version: v2
allowed_roles: [public]
url: /docs/api/rate-limits
---

# API Rate Limits and Quotas

NimbusCloud protects platform stability using a distributed **token-bucket rate limiter** keyed by organization ID and API key prefix.

## Plan Limits

| Plan Tier | Sustained Requests / Min | Burst Cap (10s) | Concurrent SSE Streams |
|---|---|---|---|
| Sandbox | 60 req/min | 20 | 5 |
| Pro | 1,200 req/min | 150 | 50 |
| Enterprise | 10,000 req/min | 1,000 | 500 |

## Response Headers

Every API response includes standard rate-limit headers:

- `X-RateLimit-Limit`: Maximum requests allowed in the current 60-second window.
- `X-RateLimit-Remaining`: Tokens left before throttling begins.
- `X-RateLimit-Reset`: Unix epoch timestamp (UTC seconds) when the bucket refills.
- `Retry-After`: Seconds to wait after receiving HTTP `429` (`ERR_RATE_429`).

## Backoff Strategy

When your client receives HTTP `429`, stop sending burst traffic immediately and retry using **exponential backoff with full jitter** starting at `500 ms` up to `32 s`. The official Python and TypeScript SDKs implement this automatically.
