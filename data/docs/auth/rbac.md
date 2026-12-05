---
doc_id: auth/rbac
title: Role-Based Access Control (RBAC)
version: v2
allowed_roles: [public]
url: /docs/auth/rbac
---

# Role-Based Access Control (RBAC)

NimbusCloud enforces fine-grained Role-Based Access Control (RBAC) across organizations, projects, and document indexes.

## Built-in Roles

| Role | Projects Read | Projects Write | Billing & Invoices | Manage Members | Delete Organization |
|---|---|---|---|---|---|
| `viewer` | Yes | No | No | No | No |
| `member` | Yes | Yes | No | No | No |
| `support` | Yes | Limited | View Only | No | No |
| `admin` | Yes | Yes | Yes | Yes | Yes |

## Custom Role Policies

Enterprise plans support custom JSON policies attached to service accounts. Deny rules always override allow rules regardless of evaluation order.

```json
{
  "role": "release_bot",
  "allow": ["deployments:create", "deployments:read", "artifacts:push"],
  "deny": ["billing:*", "org:delete"]
}
```

## Auditing Permission Changes

Every role grant, revocation, or policy edit writes an immutable audit event with `actor_id`, `target_principal`, `previous_roles`, and `new_roles`. Export audit logs to S3 or Datadog via **Settings > Compliance > Log Streams**.
