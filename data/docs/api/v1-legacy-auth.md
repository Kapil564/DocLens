---
doc_id: api/v1-legacy-auth
title: Legacy API v1 Authentication (Deprecated)
version: v1
allowed_roles: [public]
url: /docs/api/v1-legacy-auth
deprecated: true
---

# Legacy API v1 Authentication (Deprecated)

> Note: API v1 authentication using `X-API-Token` is deprecated and scheduled for removal on 2027-03-01. Migrate to `v2` Bearer tokens (`Authorization: Bearer nb_live_...`).

## Legacy Header Format

API `v1` endpoints expected a static organization token passed in the `X-API-Token` header without dual-key rotation support.
