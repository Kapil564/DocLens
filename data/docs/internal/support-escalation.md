---
doc_id: internal/support-escalation
title: Support Tier-2 Escalation Playbook
version: v2
allowed_roles: [support, admin]
url: /docs/internal/support-escalation
---

# Support Tier-2 Escalation Playbook

**Restricted: Support & Admin Personnel Only (`allowed_roles: [support, admin]`).**

Follow this playbook when a Pro or Enterprise customer reports persistent `ERR_WEBHOOK_502` or `ERR_QUOTA_402` incidents.

## Temporary Quota Override

Tier-2 support engineers may grant a **48-hour emergency quota buffer** (+25% burst allowance) while the customer's billing team updates an expired credit card. Run `nimbus-support quota-override --org <org_id> --ttl 48h --ticket <zendesk_id>`.

## Inspecting Customer Webhook Failures

Never inspect raw customer webhook payloads unless the customer explicitly attaches a sanitized sample. Use `nimbus-support dlq inspect --org <org_id> --headers-only` to view HTTP status codes, TLS handshake errors, and response latency histograms.
