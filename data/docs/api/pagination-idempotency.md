---
doc_id: api/pagination-idempotency
title: Pagination and Idempotency Keys
version: v2
allowed_roles: [public]
url: /docs/api/pagination-idempotency
---

# Pagination and Idempotency Keys

List endpoints use **cursor-based pagination** for consistent reads even while records are inserted or deleted. Mutating `POST` endpoints support idempotency keys to prevent duplicate side effects on network retries.

## Cursor Pagination

Pass `limit` (1 to 100, default 25) and `cursor` (from the previous response's `next_cursor` field). When `has_more` is `false`, you have reached the end of the result set.

```json
{
  "data": [{"id": "proj_01J9X", "name": "payments-core"}],
  "next_cursor": "cur_eyJpZCI6InByb2pfMDFKOVgifQ==",
  "has_more": true
}
```

Do not attempt to decode or construct `cursor` tokens manually; treat them as opaque strings.

## Idempotency Keys

Send an `Idempotency-Key` header (UUID v4 recommended, max 128 characters) on `POST /v2/deployments`, `POST /v2/invoices/pay`, and `POST /v2/webhooks`.

NimbusCloud caches the first response status and JSON body for **24 hours**. Reusing the same `Idempotency-Key` with a different request payload returns HTTP `409` (`ERR_IDEMPOTENCY_409`).
