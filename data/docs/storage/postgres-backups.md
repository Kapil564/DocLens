---
doc_id: storage/postgres-backups
title: Managed PostgreSQL Backups and PITR
version: v2
allowed_roles: [public]
url: /docs/storage/postgres-backups
---

# Managed PostgreSQL Backups and PITR

NimbusCloud Managed PostgreSQL instances run continuous WAL archiving for **Point-in-Time Recovery (PITR)** alongside automated daily snapshots.

## Retention Windows

- **Sandbox**: Daily snapshots retained for 3 days; PITR disabled.
- **Pro**: Daily snapshots retained for 14 days; 7-day PITR window.
- **Enterprise**: Daily snapshots retained for 35 days; 30-day PITR window with cross-region replication.

## Restoring to a Timestamp

Restore into a separate clone instance first to avoid overwriting live production tables:

```bash
nimbus db restore --cluster prod-pg-01 \
  --target-time "2026-11-15T14:22:00Z" \
  --into prod-pg-01-recovery
```

Verify row counts and vector index integrity before swapping connection strings.
