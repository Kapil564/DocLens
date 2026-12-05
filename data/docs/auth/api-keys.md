---
doc_id: auth/api-keys
title: API Key Authentication
version: v2
allowed_roles: [public]
url: /docs/auth/api-keys
---

# API Key Authentication

Every request to the NimbusCloud REST API must present a valid credential via the `Authorization: Bearer <token>` header or an `X-Nimbus-Key` header for legacy proxy integrations.

## Key Prefixes and Scopes

API keys are scoped at creation time to one of three permission tiers: `read_only`, `write_projects`, or `org_admin`.

- `nb_live_`: Production traffic, billed against your organization quota.
- `nb_test_`: Sandbox traffic, isolated from production databases.
- `nb_svc_`: Short-lived machine service tokens issued by OIDC workload identity federation.

## Key Rotation Without Downtime

NimbusCloud supports **dual-active key windows** lasting up to 72 hours during rotation.

1. Generate a secondary key in the console or call `POST /v2/auth/keys/rotate`.
2. Deploy the new `NIMBUS_API_KEY` across your application fleet.
3. Monitor `key_id` usage metrics in **Observability > Auth Logs** until traffic on the old key drops to zero.
4. Revoke the previous key with `DELETE /v2/auth/keys/{key_id}`.

## Common Rejection Reasons

Requests failing signature or scope checks return HTTP `401` (`ERR_TOKEN_401`) or HTTP `403` (`ERR_AUTH_403`). Ensure clocks are NTP-synced within 30 seconds when using short-lived OIDC service tokens.
