---
doc_id: migrations/v1-to-v2
title: Migrating from API v1 to v2
version: v2
allowed_roles: [public]
url: /docs/migrations/v1-to-v2
---

# Migrating from API v1 to v2

API `v1` is deprecated and enters end-of-life on **2027-03-01**. Upgrading to `v2` introduces cursor pagination, dual-key rotation, and structured error codes.

## Breaking Changes Summary

| Area | API v1 (Deprecated) | API v2 (Current) |
|---|---|---|
| Pagination | `page` & `per_page` offsets | Opaque `cursor` & `limit` |
| Auth Header | `X-API-Token` | `Authorization: Bearer <token>` |
| Error Payload | Plain string `message` | Structured `error.code` (`ERR_*`) + `request_id` |
| Webhook Signing | `X-Hub-Signature` (SHA-1) | `X-Nimbus-Signature` (`t=...,v1=...` HMAC-SHA256) |

## Migration Checklist

1. Replace offset pagination loops with `next_cursor` iteration.
2. Update webhook consumers to verify `X-Nimbus-Signature` with a 300-second replay tolerance.
3. Update error handlers to switch on `error.code` (such as `ERR_RATE_429` or `ERR_SYNC_409`) instead of parsing human-readable strings.
