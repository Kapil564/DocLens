---
doc_id: internal/admin-incident-runbook
title: Internal Admin Incident Runbook
version: v2
allowed_roles: [admin]
url: /docs/internal/admin-incident-runbook
---

# Internal Admin Incident Runbook

**Restricted: Organization Administrators Only (`allowed_roles: [admin]`).**

This runbook documents emergency break-glass procedures when regional edge gateways or PostgreSQL primary nodes degrade.

## Emergency Break-Glass Token Revocation

If a production `nb_live_` key is leaked in public source control, immediately call the internal admin endpoint `POST /internal/v2/admin/keys/emergency-revoke` with `reason="compromised_key"` and `revoke_sessions=true`. This purges the edge Redis token cache across all three regions within 2 seconds.

## Database Failover Procedure

When primary PostgreSQL write latency exceeds 500 ms for 3 consecutive minutes, promote the synchronous standby in `us-east-1b` using `nimbus-ops db promote --cluster prod-pg-01 --confirm`. Verify `pg_stat_replication` lag is `0 bytes` before resuming ingestion workers.
