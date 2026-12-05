---
doc_id: deployments/zero-downtime
title: Zero-Downtime Blue/Green Deployments
version: v2
allowed_roles: [public]
url: /docs/deployments/zero-downtime
---

# Zero-Downtime Blue/Green Deployments

Every production `nimbus deploy` executes a **blue/green traffic cutover** so active user connections drain gracefully without dropped requests.

## Health Check Probes

Your `nimbus.yaml` must declare a readiness endpoint returning HTTP `200` within 2 seconds:

```yaml
service: docs-api
port: 8000
healthcheck:
  path: /health
  interval_seconds: 5
  timeout_seconds: 2
  healthy_threshold: 3
```

Traffic shifts to the green revision only after 3 consecutive healthy probes pass across all availability zones.

## Instant Rollback

If error rates exceed 1% or p95 latency spikes after cutover, run `nimbus rollback --to previous` to flip the edge load balancer back to the warm blue revision in under 5 seconds. Blue containers remain warm for 30 minutes post-deploy.
