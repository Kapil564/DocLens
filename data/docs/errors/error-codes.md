---
doc_id: errors/error-codes
title: Error Codes Reference
version: v2
allowed_roles: [public]
url: /docs/errors/error-codes
---

# Error Codes Reference

All NimbusCloud API errors return a structured JSON envelope containing `error.code`, `error.message`, `error.request_id`, and `error.doc_url`.

## Authentication and Authorization Errors

| Error Code | HTTP Status | Meaning | Remediation |
|---|---|---|---|
| `ERR_TOKEN_401` | 401 | Missing, malformed, or expired bearer token | Refresh JWT or verify `NIMBUS_API_KEY` environment variable |
| `ERR_AUTH_403` | 403 | Token is valid but lacks required RBAC scope or role | Grant the missing role or regenerate key with required scope |
| `ERR_SSO_403` | 403 | SAML assertion missing `nimbus_groups` or clock skew > 30s | Check IdP group mapping and NTP synchronization |

## Traffic, Quota, and Conflict Errors

| Error Code | HTTP Status | Meaning | Remediation |
|---|---|---|---|
| `ERR_QUOTA_402` | 402 | Monthly compute or storage quota exhausted | Upgrade plan or raise hard spend cap in Billing Settings |
| `ERR_IDEMPOTENCY_409` | 409 | `Idempotency-Key` reused with a different request body | Generate a fresh UUID v4 per distinct mutation payload |
| `ERR_SYNC_409` | 409 | Optimistic lock conflict on concurrent resource update | Fetch latest `etag` / `version` and retry the `PATCH` request |
| `ERR_RATE_429` | 429 | Token bucket rate limit exceeded | Honor `Retry-After` header and apply jittered exponential backoff |

## Downstream and Webhook Errors

| Error Code | HTTP Status | Meaning | Remediation |
|---|---|---|---|
| `ERR_WEBHOOK_502` | 502 | Customer webhook endpoint timed out (>5s) or failed TLS | Return HTTP 200 immediately before async processing |
| `ERR_EDGE_504` | 504 | Regional gateway upstream deadline exceeded (30s) | Reduce batch size or query smaller pagination `limit` |
