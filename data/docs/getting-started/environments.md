---
doc_id: getting-started/environments
title: Environments and Regions
version: v2
allowed_roles: [public]
url: /docs/getting-started/environments
---

# Environments and Regions

NimbusCloud isolates workloads across **Sandbox** and **Production** environments, each pinned to a specific data residency region.

## Regional Endpoints

Choose the base URL closest to your compute cluster to minimize p95 round-trip latency.

| Region Code | Location | Base API URL | Data Residency |
|---|---|---|---|
| `us-east-1` | Virginia, USA | `https://us-east.api.nimbuscloud.dev` | United States |
| `eu-central-1` | Frankfurt, Germany | `https://eu.api.nimbuscloud.dev` | European Union (GDPR) |
| `ap-south-1` | Mumbai, India | `https://in.api.nimbuscloud.dev` | India |

## Sandbox vs Production Behavior

Sandbox workspaces share multi-tenant bursts capped at 60 requests per minute and automatically expire webhook logs after 7 days. Production workspaces support dedicated VPC peering, custom mTLS certificates, and 90-day audit retention.

### Promoting Configuration

Use `nimbus env promote --from sandbox --to production` to export environment variables and webhook subscriptions without copying secret values.
